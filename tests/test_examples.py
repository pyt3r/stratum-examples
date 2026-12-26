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
COLD = ROOT / "01-cold-chain"
IMAGE = (
    "python:3.12.16-slim@"
    "sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)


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


class ColdChainLabTests(unittest.TestCase):
    def test_inventory_pins_and_names(self):
        text = (COLD / "vm" / "inventory.toml").read_text()
        self.assertIn('vmboot_image = "pyt3r/vmboot:0.0.20261223163806"', text)
        self.assertIn('box = "stratum/agent"', text)
        self.assertIn('box_version = "0.0.20261223163806"', text)
        self.assertIn('core_vm = "hub"', text)
        self.assertIn('name_prefix = "coldchain"', text)
        self.assertIn('tailnet = "replace-with-tailnet"', text)
        req = (COLD / "requirements.txt").read_text().strip()
        self.assertEqual(req, "vmboot==0.0.20261223163806")

    def test_caddy_routes_tower_and_keeps_komodo(self):
        text = (COLD / "vm" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
        self.assertIn("handle_path /tower*", text)
        self.assertIn("reverse_proxy tower:8080", text)
        self.assertIn("reverse_proxy 127.0.0.1:9120", text)
        self.assertIn("reverse_proxy 127.0.0.1:8080", text)

    def test_compose_has_healthcheck_volume_and_pinned_image(self):
        text = (COLD / "vm" / "guest" / "stacks" / "tower" / "compose.yaml").read_text()
        self.assertIn(IMAGE, text)
        self.assertIn("healthcheck:", text)
        self.assertIn("tower-data:/data", text)
        self.assertIn("container_name: tower", text)
        self.assertNotIn("ports:", text)

    def test_overlay_actions_and_procedures(self):
        payload = json.loads(
            (
                COLD / "vm" / "machines" / "hub" / "overlay" / "komodo" / "actions.json"
            ).read_text()
        )
        names = {row["name"] for row in payload["actions"]}
        procedures = {row["name"] for row in payload["procedures"]}
        for name in (
            "tower-deploy",
            "tower-status",
            "tower-crash",
            "tower-recovery-drill",
            "vmboot-pull-images-hub",
        ):
            self.assertIn(name, names)
        self.assertIn("tower-deploy-and-check", procedures)
        self.assertIn("tower-recovery-drill", procedures)
        scripts = payload["scripts"]
        for row in payload["actions"]:
            self.assertIn(row["script"], scripts)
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

    def test_render_with_pinned_vmboot(self):
        vmboot = shutil.which("vmboot")
        self.assertTrue(vmboot, "vmboot is not on PATH")
        with tempfile.TemporaryDirectory() as raw:
            lab = Path(raw) / "lab"
            shutil.copytree(
                COLD,
                lab,
                ignore=shutil.ignore_patterns("build", ".generated", ".vagrant", "secrets"),
            )
            env = os.environ.copy()
            env["PATH"] = str(Path(vmboot).parent) + os.pathsep + env.get("PATH", "")
            run([vmboot, "host", "render"], cwd=lab, env=env)
            guest_routes = (lab / "build" / "guest" / "docker-admin" / "routes.Caddyfile").read_text()
            self.assertIn("handle_path /tower*", guest_routes)
            vm_env = (lab / "vm" / "machines" / "hub" / ".generated" / "vm.env").read_text()
            self.assertIn("TS_HOSTNAME=coldchain-hub", vm_env)
            self.assertIn("TS_TAG=coldchain-hub", vm_env)
            self.assertIn("KOMODO_STACK_SERVERS=", vm_env)
            self.assertIn("STRATUM_PROFILES=hub,managed", vm_env)
            generated = json.loads((lab / "vm" / "guest" / "komodo" / "actions.json").read_text())
            generated_names = {row["name"] for row in generated["actions"]}
            self.assertIn("vmboot-pull-images-hub", generated_names)
            self.assertNotIn("tower-deploy", generated_names)
            overlay = json.loads(
                (lab / "vm" / "machines" / "hub" / "overlay" / "komodo" / "actions.json").read_text()
            )
            overlay_names = {row["name"] for row in overlay["actions"]}
            self.assertIn("tower-deploy", overlay_names)
            profile = json.loads((lab / "vm" / "machines" / "hub" / "profile.json").read_text())
            self.assertEqual(profile["box"], "stratum/agent")
            self.assertEqual(profile["box_version"], "0.0.20261223163806")
            self.assertTrue(profile["overlay_dir"].endswith("vm/machines/hub/overlay"))

    def test_app_health_crash_and_sqlite(self):
        app = COLD / "vm" / "guest" / "stacks" / "tower" / "app"
        with tempfile.TemporaryDirectory() as raw:
            data = Path(raw)
            env = os.environ.copy()
            env["TOWER_DATA"] = str(data)
            env["TOWER_HOST"] = "127.0.0.1"
            env["TOWER_PORT"] = "18080"
            proc = subprocess.Popen(
                [sys.executable, "server.py"],
                cwd=app,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18080/health")
                urllib.request.urlopen("http://127.0.0.1:18080/api/state", timeout=2).read()
                self.assertTrue((data / "tower.db").is_file())
                req = urllib.request.Request("http://127.0.0.1:18080/crash", method="POST")
                urllib.request.urlopen(req, timeout=2).read()
                proc.wait(timeout=5)
                self.assertEqual(proc.returncode, 1)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)
            proc = subprocess.Popen(
                [sys.executable, "server.py"],
                cwd=app,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                self._wait_health("http://127.0.0.1:18080/health")
                self.assertTrue((data / "tower.db").is_file())
            finally:
                proc.kill()
                proc.wait(timeout=5)

    def test_compose_crash_recovery(self):
        if not docker_available():
            self.skipTest("Docker is not available")
        compose = COLD / "vm" / "guest" / "stacks" / "tower" / "compose.yaml"
        app = COLD / "vm" / "guest" / "stacks" / "tower" / "app"
        project = "tower-validate"
        network = "coldchain-plane_default"
        run(["docker", "network", "create", network], check=False)
        with tempfile.TemporaryDirectory() as raw:
            override = Path(raw) / "override.yaml"
            override.write_text(
                "\n".join(
                    [
                        "services:",
                        "  tower:",
                        "    volumes:",
                        f"      - {app}:/app:ro",
                        "      - tower-data:/data",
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
            self.assertIn("tower", config.stdout)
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
                self._wait_container_healthy("tower")
                before = run(
                    ["docker", "inspect", "-f", "{{.State.StartedAt}}", "tower"]
                ).stdout.strip()
                run(
                    [
                        "docker",
                        "exec",
                        "tower",
                        "python",
                        "-c",
                        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/crash', data=b'')",
                    ],
                    check=False,
                )
                time.sleep(2)
                self._wait_container_healthy("tower")
                after = run(
                    ["docker", "inspect", "-f", "{{.State.StartedAt}}", "tower"]
                ).stdout.strip()
                self.assertNotEqual(before, after)
                run(
                    [
                        "docker",
                        "exec",
                        "tower",
                        "python",
                        "-c",
                        "import os; assert os.path.isfile('/data/tower.db')",
                    ]
                )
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
