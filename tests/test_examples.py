"""Validate the example labs without booting a VM."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / "01-personal-server"
MULTI = ROOT / "02-multi-vm"
RECOVER = ROOT / "03-recovery"
DEV = ROOT / "04-development"
REGISTRY = ROOT / "05-private-registry"
HOME = ROOT / "06-home-ops"
COLD = ROOT / "07-cold-chain"
IMAGE = (
    "python:3.12.16-slim@"
    "sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
VERSION = "0.0.20261230134450"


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


def stop_process(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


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
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn('default = "stratvm/agent"', text)
        self.assertIn(f'version = "{VERSION}"', text)
        self.assertIn('core_vm = "hub"', text)
        self.assertIn('name_prefix = "personal"', text)
        self.assertIn('tailnet = "replace-with-tailnet"', text)
        req = (LAB / "requirements.txt").read_text().strip()
        self.assertEqual(req, f"stratvm=={VERSION}")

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
            self.assertFalse(name.startswith("stratvm-"))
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

    def test_render_with_pinned_stratvm(self):
        stratvm = shutil.which("stratvm")
        self.assertTrue(stratvm, "stratvm is not on PATH")
        with tempfile.TemporaryDirectory() as raw:
            lab = Path(raw) / "lab"
            shutil.copytree(
                LAB,
                lab,
                ignore=shutil.ignore_patterns("build", ".generated", ".vagrant", "secrets"),
            )
            env = os.environ.copy()
            env["PATH"] = str(Path(stratvm).parent) + os.pathsep + env.get("PATH", "")
            run([stratvm, "host", "render"], cwd=lab, env=env)
            guest_routes = (lab / "build" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
            self.assertIn("handle_path /notes*", guest_routes)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=personal-hub", vm_env)
            self.assertIn("TS_TAG=personal-hub", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=personal-hub", vm_env)
            self.assertIn("STRATVM_PROFILES=hub,managed", vm_env)
            generated = json.loads((lab / "vm" / "guest" / "komodo" / "actions.json").read_text())
            generated_names = {row["name"] for row in generated["actions"]}
            self.assertIn("stratvm-pull-images-hub", generated_names)
            self.assertIn("notes-status", generated_names)
            self.assertIn("notes-redeploy", generated_names)
            assembled = json.loads((lab / "build" / "guest" / "komodo" / "actions.json").read_text())
            assembled_names = {row["name"] for row in assembled["actions"]}
            self.assertIn("notes-status", assembled_names)
            self.assertIn("notes-redeploy", assembled_names)
            self.assertIn("run", generated["scripts"])
            profile = json.loads((lab / "vm" / "machines" / "hub" / "profile.json").read_text())
            self.assertEqual(profile["box"], "stratvm/agent")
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
                [sys.executable, str(app / "notes.py")],
                cwd=ROOT,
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
                stop_process(proc)

            proc = subprocess.Popen(
                [sys.executable, str(app / "notes.py")],
                cwd=ROOT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18080/health")
                self.assertTrue((data / "notes.db").is_file())
            finally:
                stop_process(proc)

    def test_compose_persistence(self):
        if not docker_available():
            self.skipTest("Docker is not available")
        compose = LAB / "vm" / "guest" / "stacks" / "notes" / "compose.yaml"
        app = LAB / "vm" / "guest" / "stacks" / "notes" / "app"
        project = "notes-validate"
        network = "stratvm_default"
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


def copy_lab(source):
    raw = tempfile.TemporaryDirectory()
    lab = Path(raw.name) / "lab"
    shutil.copytree(
        source,
        lab,
        ignore=shutil.ignore_patterns("build", ".generated", ".vagrant", "secrets", ".venv"),
    )
    return raw, lab


def render_lab(lab):
    stratvm = shutil.which("stratvm")
    if not stratvm:
        raise AssertionError("stratvm is not on PATH")
    env = os.environ.copy()
    env["PATH"] = str(Path(stratvm).parent) + os.pathsep + env.get("PATH", "")
    run([stratvm, "host", "render"], cwd=lab, env=env)
    return stratvm


class PersonalServerOptionalKomodoTests(unittest.TestCase):
    def test_notes_only_caddyfile_sends_root_to_notes(self):
        text = (LAB / "vm" / "guest" / "docker-admin" / "routes-notes.Caddyfile").read_text()
        self.assertIn("handle_path /notes*", text)
        self.assertIn("reverse_proxy notes:8080", text)
        self.assertNotIn("9120", text)
        self.assertNotIn("dozzle", text)

    def test_render_without_core_vm_starts_unmanaged(self):
        raw, lab = copy_lab(LAB)
        try:
            inventory = lab / "vm" / "inventory.toml"
            inventory.write_text(inventory.read_text().replace('core_vm = "hub"\n', ""))
            (lab / "vm" / "komodo" / "actions.json").unlink()
            generated_actions = lab / "vm" / "guest" / "komodo" / "actions.json"
            if generated_actions.exists():
                generated_actions.unlink()
            routes = lab / "vm" / "guest" / "docker-admin" / "routes.Caddyfile"
            routes.write_text(
                (lab / "vm" / "guest" / "docker-admin" / "routes-notes.Caddyfile").read_text()
            )
            render_lab(lab)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("STRATVM_PROFILES=\n", vm_env)
            self.assertNotIn("KOMODO_STACK_SERVERS", vm_env)
            self.assertFalse((lab / "vm" / "guest" / "komodo" / "actions.json").exists())
            guest_routes = (
                lab / "build" / "guest" / "docker-admin" / "routes.Caddyfile"
            ).read_text()
            self.assertIn("reverse_proxy notes:8080", guest_routes)
        finally:
            raw.cleanup()


class MultiVmLabTests(unittest.TestCase):
    def test_inventory_pins_two_vms_and_app_stack_server(self):
        text = (MULTI / "vm" / "inventory.toml").read_text()
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn(f'version = "{VERSION}"', text)
        self.assertIn('core_vm = "hub"', text)
        self.assertIn('name_prefix = "multi"', text)
        self.assertIn('name = "hub"', text)
        self.assertIn('name = "app"', text)
        req = (MULTI / "requirements.txt").read_text().strip()
        self.assertEqual(req, f"stratvm=={VERSION}")

    def test_app_overlay_serves_notes(self):
        text = (
            MULTI / "vm" / "machines" / "app" / "overlay" / "docker-admin" / "routes.Caddyfile"
        ).read_text()
        self.assertIn("reverse_proxy notes:8080", text)
        compose = (MULTI / "vm" / "guest" / "stacks" / "notes" / "compose.yaml").read_text()
        self.assertIn("/work/stratvm/stacks/notes/app", compose)
        self.assertIn("stratvm_default", compose)

    def test_render_deploys_stack_onto_app(self):
        raw, lab = copy_lab(MULTI)
        try:
            render_lab(lab)
            hub = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            app = (lab / "vm" / "machines" / "app" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=multi-hub", hub)
            self.assertIn("TS_HOSTNAME=multi-app", app)
            self.assertIn("STRATVM_PROFILES=hub,managed", hub)
            self.assertIn("STRATVM_PROFILES=managed", app)
            self.assertIn("KOMODO_STACK_SERVERS=multi-app", hub)
            self.assertNotIn("KOMODO_STACK_SERVERS=multi-hub", hub)
            generated = json.loads((lab / "vm" / "guest" / "komodo" / "actions.json").read_text())
            names = {row["name"] for row in generated["actions"]}
            self.assertIn("notes-status", names)
            self.assertTrue(
                (lab / "vm" / "machines" / "app" / "overlay" / "docker-admin" / "routes.Caddyfile").is_file()
            )
        finally:
            raw.cleanup()


class RecoveryLabTests(unittest.TestCase):
    def test_inventory_pins_and_crash_files(self):
        text = (RECOVER / "vm" / "inventory.toml").read_text()
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn(f'version = "{VERSION}"', text)
        self.assertIn('core_vm = "hub"', text)
        self.assertIn('name_prefix = "recover"', text)
        self.assertEqual((RECOVER / "requirements.txt").read_text().strip(), f"stratvm=={VERSION}")
        compose = (RECOVER / "vm" / "guest" / "stacks" / "notes" / "compose.yaml").read_text()
        self.assertIn("notes-data:/data", compose)
        self.assertIn("/work/stratvm/stacks/notes/app", compose)
        notes = (RECOVER / "vm" / "guest" / "stacks" / "notes" / "app" / "notes.py").read_text()
        self.assertIn('path == "/crash"', notes)
        self.assertIn("os._exit(1)", notes)
        payload = json.loads((RECOVER / "vm" / "komodo" / "actions.json").read_text())
        names = {row["name"] for row in payload["actions"]}
        self.assertEqual(names, {"notes-status", "notes-crash", "notes-recovery-drill"})
        self.assertFalse((RECOVER / "vm" / "machines" / "hub" / "overlay").exists())

    def test_render_with_pinned_stratvm(self):
        raw, lab = copy_lab(RECOVER)
        try:
            render_lab(lab)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=recover-hub", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=recover-hub", vm_env)
            generated = json.loads((lab / "vm" / "guest" / "komodo" / "actions.json").read_text())
            names = {row["name"] for row in generated["actions"]}
            self.assertIn("notes-crash", names)
            self.assertIn("notes-recovery-drill", names)
        finally:
            raw.cleanup()

    def test_crash_keeps_sqlite(self):
        app = RECOVER / "vm" / "guest" / "stacks" / "notes" / "app"
        with tempfile.TemporaryDirectory() as raw:
            data = Path(raw)
            env = os.environ.copy()
            env["NOTES_DATA"] = str(data)
            env["NOTES_HOST"] = "127.0.0.1"
            env["NOTES_PORT"] = "18082"
            proc = subprocess.Popen(
                [sys.executable, str(app / "notes.py")],
                cwd=ROOT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18082/health")
                status, created = request_json(
                    "http://127.0.0.1:18082/api/notes",
                    method="POST",
                    payload={"title": "Keep", "body": "Volume"},
                )
                self.assertEqual(status, 201)
                note_id = created["id"]
                try:
                    urllib.request.urlopen("http://127.0.0.1:18082/crash", timeout=2)
                except (urllib.error.URLError, TimeoutError, ConnectionError):
                    pass
                proc.wait(timeout=5)
                self.assertIsNotNone(proc.returncode)
            finally:
                stop_process(proc)

            proc = subprocess.Popen(
                [sys.executable, str(app / "notes.py")],
                cwd=ROOT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18082/health")
                status, listed = request_json("http://127.0.0.1:18082/api/notes")
                self.assertEqual(status, 200)
                self.assertEqual(listed["notes"][0]["id"], note_id)
                self.assertEqual(listed["notes"][0]["title"], "Keep")
                self.assertTrue((data / "notes.db").is_file())
            finally:
                stop_process(proc)

    def test_compose_crash_keeps_volume(self):
        if not docker_available():
            self.skipTest("Docker is not available")
        compose = RECOVER / "vm" / "guest" / "stacks" / "notes" / "compose.yaml"
        app = RECOVER / "vm" / "guest" / "stacks" / "notes" / "app"
        project = "notes-recovery"
        network = "stratvm_default"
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
                        "import json,urllib.request; req=urllib.request.Request('http://127.0.0.1:8080/api/notes', data=json.dumps({'title':'Keep','body':'Crash'}).encode(), headers={'Content-Type':'application/json'}, method='POST'); urllib.request.urlopen(req, timeout=3)",
                    ]
                )
                run(
                    [
                        "docker",
                        "exec",
                        "notes",
                        "python",
                        "-c",
                        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/crash', timeout=3)",
                    ],
                    check=False,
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


class DevelopmentLabTests(unittest.TestCase):
    def test_inventory_mounts_and_has_no_overlay(self):
        text = (DEV / "vm" / "inventory.toml").read_text()
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn('core_vm = "dev"', text)
        self.assertIn('name_prefix = "devlab"', text)
        self.assertIn('sync = "mount"', text)
        self.assertEqual((DEV / "requirements.txt").read_text().strip(), f"stratvm=={VERSION}")
        self.assertFalse((DEV / "vm" / "machines" / "dev" / "overlay").exists())
        html = (DEV / "vm" / "guest" / "stacks" / "notes" / "app" / "index.html").read_text()
        self.assertIn("Edit this sentence on the host, then reload the page.", html)
        compose = (DEV / "vm" / "guest" / "stacks" / "notes" / "compose.yaml").read_text()
        self.assertIn("/work/stratvm/stacks/notes/app", compose)

    def test_render_with_pinned_stratvm(self):
        raw, lab = copy_lab(DEV)
        try:
            render_lab(lab)
            vm_env = (lab / "vm" / "machines" / "dev" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=devlab-dev", vm_env)
            self.assertIn("TS_TAG=devlab-dev", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=devlab-dev", vm_env)
            profile = json.loads((lab / "vm" / "machines" / "dev" / "profile.json").read_text())
            self.assertEqual(profile["sync"], "mount")
            assembled = (lab / "build" / "guest" / "stacks" / "notes" / "app" / "index.html").read_text()
            self.assertIn("Edit this sentence on the host, then reload the page.", assembled)
        finally:
            raw.cleanup()


class PrivateRegistryLabTests(unittest.TestCase):
    def test_inventory_registry_fields_and_artifacts(self):
        text = (REGISTRY / "vm" / "inventory.toml").read_text()
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn('stratvm_source = "public"', text)
        self.assertIn('source = "registry"', text)
        self.assertIn('registry_vm = "registry"', text)
        self.assertIn('namespace = "registry"', text)
        self.assertIn('name_prefix = "registry"', text)
        self.assertNotIn("core_vm", text)
        self.assertIn('name = "registry"', text)
        self.assertIn('name = "app"', text)
        self.assertIn('path = "packages/notes"', text)
        self.assertIn('context = "web/notes"', text)
        self.assertEqual((REGISTRY / "requirements.txt").read_text().strip(), f"stratvm=={VERSION}")
        dockerfile = (REGISTRY / "web" / "notes" / "Dockerfile").read_text()
        self.assertIn("PACKAGE_INDEX_URL", dockerfile)
        self.assertIn("PACKAGE_VERSION", dockerfile)
        self.assertIn("IMAGE_VERSION", dockerfile)
        compose = (REGISTRY / "vm" / "guest" / "stacks" / "notes" / "compose.yaml").read_text()
        self.assertIn("STRATVM_IMAGE_NOTES", compose)
        self.assertNotIn("/app:ro", compose)
        self.assertTrue((REGISTRY / "packages" / "notes" / "pyproject.toml").is_file())
        overlay = (REGISTRY / "vm" / "machines" / "registry" / "overlay" / "stacks" / "list").read_text()
        self.assertNotIn("stacks/notes/compose.yaml", overlay)

    def test_package_imports(self):
        src = str(REGISTRY / "packages" / "notes" / "src")
        sys.path.insert(0, src)
        try:
            import notes
            from notes.server import main

            self.assertTrue(callable(notes.main))
            self.assertTrue(callable(main))
        finally:
            if sys.path and sys.path[0] == src:
                sys.path.pop(0)
            sys.modules.pop("notes", None)
            sys.modules.pop("notes.server", None)

    def test_render_sets_registry_image(self):
        raw, lab = copy_lab(REGISTRY)
        try:
            render_lab(lab)
            registry = (lab / "vm" / "machines" / "registry" / ".generated" / "vm.env").read_text()
            app = (lab / "vm" / "machines" / "app" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=registry-registry", registry)
            self.assertIn("TS_HOSTNAME=registry-app", app)
            self.assertIn("STRATVM_PROFILES=registry", registry)
            self.assertIn("ROUTES_FILE=routes-registry.Caddyfile", registry)
            self.assertIn("STRATVM_PROFILES=\n", app)
            self.assertNotIn("KOMODO_STACK_SERVERS", app)
            self.assertIn(
                "STRATVM_IMAGE_NOTES=registry-registry.replace-with-tailnet.ts.net/registry/notes:latest",
                app,
            )
            self.assertIn("STRATVM_REGISTRY=registry-registry.replace-with-tailnet.ts.net", app)
            assembled = (
                lab / "build" / "guest" / "stacks" / "notes" / "compose.yaml"
            ).read_text()
            self.assertIn("STRATVM_IMAGE_NOTES", assembled)
        finally:
            raw.cleanup()


class HomeOpsLabTests(unittest.TestCase):
    def test_inventory_and_dashboard_files(self):
        text = (HOME / "vm" / "inventory.toml").read_text()
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn('name_prefix = "homeops"', text)
        self.assertEqual((HOME / "requirements.txt").read_text().strip(), f"stratvm=={VERSION}")
        routes = (HOME / "vm" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
        self.assertIn("handle_path /home*", routes)
        payload = json.loads((HOME / "vm" / "komodo" / "actions.json").read_text())
        names = {row["name"] for row in payload["actions"]}
        self.assertEqual(names, {"home-status", "home-restart-sensors", "home-redeploy"})
        self.assertNotIn("home-recovery-drill", names)

    def test_render_with_pinned_stratvm(self):
        raw, lab = copy_lab(HOME)
        try:
            render_lab(lab)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=homeops-hub", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=homeops-hub", vm_env)
        finally:
            raw.cleanup()


class ColdChainLabTests(unittest.TestCase):
    def test_inventory_and_tower_files(self):
        text = (COLD / "vm" / "inventory.toml").read_text()
        self.assertIn(f'stratvm_image = "pyt3r/stratvm:{VERSION}"', text)
        self.assertIn('name_prefix = "coldchain"', text)
        self.assertEqual((COLD / "requirements.txt").read_text().strip(), f"stratvm=={VERSION}")
        routes = (COLD / "vm" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
        self.assertIn("handle_path /tower*", routes)
        payload = json.loads((COLD / "vm" / "komodo" / "actions.json").read_text())
        names = {row["name"] for row in payload["actions"]}
        self.assertEqual(names, {"tower-status", "tower-redeploy"})
        self.assertFalse((COLD / "vm" / "machines" / "hub" / "overlay").exists())

    def test_render_with_pinned_stratvm(self):
        raw, lab = copy_lab(COLD)
        try:
            render_lab(lab)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=coldchain-hub", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=coldchain-hub", vm_env)
        finally:
            raw.cleanup()

    def test_tower_health_and_state(self):
        app = COLD / "vm" / "guest" / "stacks" / "tower" / "app"
        with tempfile.TemporaryDirectory() as raw:
            env = os.environ.copy()
            env["TOWER_DATA"] = raw
            env["TOWER_HOST"] = "127.0.0.1"
            env["TOWER_PORT"] = "18081"
            proc = subprocess.Popen(
                [sys.executable, str(app / "server.py")],
                cwd=ROOT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.time() + 10
                last = None
                while time.time() < deadline:
                    try:
                        status, payload = request_json("http://127.0.0.1:18081/api/state")
                        self.assertEqual(status, 200)
                        self.assertEqual(len(payload["shipments"]), 3)
                        return
                    except (urllib.error.URLError, TimeoutError) as exc:
                        last = exc
                        time.sleep(0.2)
                raise AssertionError(f"tower did not become healthy: {last}")
            finally:
                stop_process(proc)


class InventorySchemaTests(unittest.TestCase):
    LABS = (LAB, MULTI, RECOVER, DEV, REGISTRY, HOME, COLD)

    def test_inventories_use_schema_v2_defaults(self):
        for lab in self.LABS:
            with self.subTest(lab=lab.name):
                data = tomllib.loads((lab / "vm" / "inventory.toml").read_text())
                self.assertEqual(data["schema_version"], 2)
                self.assertNotIn("guest", data)
                self.assertNotIn("hosts", data)
                self.assertLessEqual(set(data["lab"]), {"title", "core_vm", "registry_vm"})
                self.assertEqual(data["boxes"], {"default": "stratvm/agent", "version": VERSION})
                for vm in data["vms"]:
                    self.assertLessEqual(set(vm), {"name", "sync", "cpus", "memory"})

    def test_validate_and_render_defaults(self):
        stratvm = shutil.which("stratvm")
        self.assertTrue(stratvm, "stratvm is not on PATH")
        for source in self.LABS:
            with self.subTest(lab=source.name):
                raw, lab = copy_lab(source)
                try:
                    result = run([stratvm, "validate"], cwd=lab)
                    warnings = [line for line in result.stdout.splitlines() if "Warning" in line]
                    self.assertEqual(len(warnings), 1, result.stdout)
                    self.assertIn("replace-with-tailnet", warnings[0])
                    self.assertIn("schema version 2", result.stdout)
                    render_lab(lab)
                    data = tomllib.loads((lab / "vm" / "inventory.toml").read_text())
                    tasks = (lab / ".vscode" / "tasks.json").read_text()
                    for vm in data["vms"]:
                        self.assertIn(f"Open Browser {vm['name']}", tasks)
                        env = (lab / "vm" / "machines" / vm["name"] / ".generated" / "vm.env").read_text()
                        self.assertIn("STRATVM_WORK=/work/stratvm\n", env)
                        self.assertIn("COMPOSE_PROJECT_NAME=stratvm\n", env)
                finally:
                    raw.cleanup()


if __name__ == "__main__":
    unittest.main()
