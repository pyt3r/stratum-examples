"""Validate the example labs without booting a VM."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "01-personal-server"
IMAGE = (
    "python:3.12.16-slim@"
    "sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
VERSION = "0.0.20261228145955"


def run(command, cwd=None, check=True, env=None):
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
    )
    if check and result.returncode != 0:
        raise AssertionError(
            f"{command} failed ({result.returncode})\n{result.stdout}\n{result.stderr}"
        )
    return result


def docker_available():
    result = subprocess.run(
        ["docker", "info"],
        text=True,
        capture_output=True,
    )
    return result.returncode == 0


def request_json(url, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=2) as response:
        body = response.read()
        return response.status, json.loads(body.decode() or "{}")


class PersonalServerLabTests(unittest.TestCase):
    def test_inventory_pins_and_names(self):
        text = (LAB / "vm" / "inventory.toml").read_text()
        self.assertIn(f'vmboot_image = "pyt3r/vmboot:{VERSION}"', text)
        self.assertIn('box = "stratum/agent"', text)
        self.assertIn(f'box_version = "{VERSION}"', text)
        self.assertIn('core_vm = "hub"', text)
        self.assertIn('name_prefix = "personal"', text)
        self.assertIn('tailnet = "replace-with-tailnet"', text)
        req = (LAB / "requirements.txt").read_text().strip()
        self.assertEqual(req, f"vmboot=={VERSION}")

    def test_caddy_routes_notes_and_keeps_komodo(self):
        text = (LAB / "vm" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
        self.assertIn("handle_path /notes*", text)
        self.assertIn("reverse_proxy notes:8080", text)
        self.assertIn("reverse_proxy 127.0.0.1:9120", text)
        self.assertIn("reverse_proxy 127.0.0.1:8080", text)

    def test_compose_has_healthcheck_volume_and_pinned_image(self):
        text = (LAB / "vm" / "guest" / "stacks" / "notes" / "compose.yaml").read_text()
        self.assertIn(IMAGE, text)
        self.assertIn("healthcheck:", text)
        self.assertIn("notes-data:/data", text)
        self.assertIn("container_name: notes", text)
        self.assertNotIn("ports:", text)
        self.assertNotIn("docker.sock", text)

    def test_lab_actions_and_procedures(self):
        payload = json.loads((LAB / "vm" / "komodo" / "actions.json").read_text())
        names = {row["name"] for row in payload["actions"]}
        procedures = {row["name"] for row in payload["procedures"]}
        for name in ("notes-status", "notes-redeploy"):
            self.assertIn(name, names)
            self.assertIn(name, procedures)
            self.assertFalse(name.startswith("vmboot-"))
        referenced = set()
        for procedure in payload["procedures"]:
            for stage in procedure["stages"]:
                for execution in stage["executions"]:
                    params = execution["execution"]["params"]
                    if execution["execution"]["type"] == "RunAction":
                        referenced.add(params["action"])
                    if execution["execution"]["type"] == "RunProcedure":
                        self.assertIn(params["procedure"], procedures)
        self.assertTrue(referenced <= names)
        self.assertFalse((LAB / "vm" / "machines" / "hub" / "overlay").exists())

    def test_render_with_pinned_vmboot(self):
        vmboot = shutil.which("vmboot")
        self.assertTrue(vmboot, "vmboot is not on PATH")
        with tempfile.TemporaryDirectory() as raw:
            lab = Path(raw) / "lab"
            shutil.copytree(
                LAB,
                lab,
                ignore=shutil.ignore_patterns("build", ".generated", ".vagrant", "secrets"),
            )
            env = os.environ.copy()
            env["PATH"] = str(Path(vmboot).parent) + os.pathsep + env.get("PATH", "")
            run([vmboot, "host", "render"], cwd=lab, env=env)
            guest_routes = (lab / "build" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
            self.assertIn("handle_path /notes*", guest_routes)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=personal-hub", vm_env)
            self.assertIn("TS_TAG=personal-hub", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=personal-hub", vm_env)
            self.assertIn("STRATUM_PROFILES=hub,managed", vm_env)
            generated = json.loads((lab / "vm" / "guest" / "komodo" / "actions.json").read_text())
            generated_names = {row["name"] for row in generated["actions"]}
            self.assertIn("vmboot-pull-images-hub", generated_names)
            self.assertIn("notes-status", generated_names)
            self.assertIn("notes-redeploy", generated_names)
            assembled = json.loads((lab / "build" / "guest" / "komodo" / "actions.json").read_text())
            assembled_names = {row["name"] for row in assembled["actions"]}
            self.assertIn("notes-status", assembled_names)
            self.assertIn("notes-redeploy", assembled_names)
            self.assertIn("run", generated["scripts"])
            profile = json.loads((lab / "vm" / "machines" / "hub" / "profile.json").read_text())
            self.assertEqual(profile["box"], "stratum/agent")
            self.assertEqual(profile["box_version"], VERSION)

    def test_notes_crud_and_sqlite(self):
        app = LAB / "vm" / "guest" / "stacks" / "notes" / "app"
        with tempfile.TemporaryDirectory() as raw:
            data = Path(raw)
            env = os.environ.copy()
            env["NOTES_DATA"] = str(data)
            env["NOTES_HOST"] = "127.0.0.1"
            env["NOTES_PORT"] = "18080"
            proc = subprocess.Popen(
                [sys.executable, "notes.py"],
                cwd=app,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18080/health")
                status, created = request_json(
                    "http://127.0.0.1:18080/api/notes",
                    method="POST",
                    payload={"title": "Groceries", "body": "Milk"},
                )
                self.assertEqual(status, 201)
                note_id = created["id"]
                status, listed = request_json("http://127.0.0.1:18080/api/notes")
                self.assertEqual(status, 200)
                self.assertEqual(listed["notes"][0]["title"], "Groceries")
                status, edited = request_json(
                    f"http://127.0.0.1:18080/api/notes/{note_id}",
                    method="PUT",
                    payload={"title": "Groceries", "body": "Milk and eggs"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(edited["body"], "Milk and eggs")
                self.assertTrue((data / "notes.db").is_file())
                status, deleted = request_json(
                    f"http://127.0.0.1:18080/api/notes/{note_id}",
                    method="DELETE",
                )
                self.assertEqual(status, 200)
                self.assertEqual(deleted["deleted"], note_id)
                status, listed = request_json("http://127.0.0.1:18080/api/notes")
                self.assertEqual(listed["notes"], [])
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)

            proc = subprocess.Popen(
                [sys.executable, "notes.py"],
                cwd=app,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18080/health")
                self.assertTrue((data / "notes.db").is_file())
            finally:
                proc.kill()
                proc.wait(timeout=5)

    def test_compose_persistence(self):
        if not docker_available():
            self.skipTest("Docker is not available")
        compose = LAB / "vm" / "guest" / "stacks" / "notes" / "compose.yaml"
        app = LAB / "vm" / "guest" / "stacks" / "notes" / "app"
        project = "notes-validate"
        network = "personal-plane_default"
        run(["docker", "network", "create", network], check=False)
        with tempfile.TemporaryDirectory() as raw:
            override = Path(raw) / "override.yaml"
            override.write_text(
                "\n".join(
                    [
                        "services:",
                        "  notes:",
                        "    volumes:",
                        f"      - {app}:/app:ro",
                        "      - notes-data:/data",
                        "",
                    ]
                )
            )
            config = run(
                [
                    "docker",
                    "compose",
                    "-p",
                    project,
                    "-f",
                    str(compose),
                    "-f",
                    str(override),
                    "config",
                ]
            )
            self.assertIn("notes", config.stdout)
            try:
                run(
                    [
                        "docker",
                        "compose",
                        "-p",
                        project,
                        "-f",
                        str(compose),
                        "-f",
                        str(override),
                        "up",
                        "-d",
                    ]
                )
                self._wait_container_healthy("notes")
                run(
                    [
                        "docker",
                        "exec",
                        "notes",
                        "python",
                        "-c",
                        "import json,urllib.request; req=urllib.request.Request('http://127.0.0.1:8080/api/notes', data=json.dumps({'title':'Keep','body':'Volume'}).encode(), headers={'Content-Type':'application/json'}, method='POST'); urllib.request.urlopen(req, timeout=3)",
                    ]
                )
                run(
                    [
                        "docker",
                        "compose",
                        "-p",
                        project,
                        "-f",
                        str(compose),
                        "-f",
                        str(override),
                        "up",
                        "-d",
                        "--force-recreate",
                    ]
                )
                self._wait_container_healthy("notes")
                listed = run(
                    [
                        "docker",
                        "exec",
                        "notes",
                        "python",
                        "-c",
                        "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8080/api/notes', timeout=3))['notes'][0]['title'])",
                    ]
                )
                self.assertEqual(listed.stdout.strip(), "Keep")
            finally:
                run(
                    [
                        "docker",
                        "compose",
                        "-p",
                        project,
                        "-f",
                        str(compose),
                        "-f",
                        str(override),
                        "down",
                        "-v",
                    ],
                    check=False,
                )

    def _wait_health(self, url):
        deadline = time.time() + 10
        last = None
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(url, timeout=1) as response:
                    if response.status == 200:
                        return
            except (urllib.error.URLError, TimeoutError) as exc:
                last = exc
            time.sleep(0.2)
        raise AssertionError(f"{url} did not become healthy: {last}")

    def _wait_container_healthy(self, name):
        deadline = time.time() + 60
        last = ""
        while time.time() < deadline:
            result = run(
                [
                    "docker",
                    "inspect",
                    "-f",
                    "{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}",
                    name,
                ],
                check=False,
            )
            last = (result.stdout or result.stderr).strip()
            if last == "healthy":
                return
            time.sleep(2)
        logs = run(["docker", "logs", name], check=False)
        raise AssertionError(f"{name} was {last}\n{logs.stdout}\n{logs.stderr}")


if __name__ == "__main__":
    unittest.main()
