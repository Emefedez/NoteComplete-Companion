"""Unit tests for NoteComplete Companion backend, security, Euro-Office, Code Runner, and updater."""

from __future__ import annotations

import base64
import json
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile
import io

from backend.server import CompanionRuntime, CompanionServer, redact_secrets
from updater import is_newer_version, parse_semver, pick_apk_asset


class TestUpdater(unittest.TestCase):
    def test_semver_comparison(self) -> None:
        self.assertTrue(is_newer_version("v0.2.0", "0.1.0"))
        self.assertTrue(is_newer_version("1.0.0", "0.9.9"))
        self.assertTrue(is_newer_version("0.2.0", "0.2.0-beta.1"))
        self.assertFalse(is_newer_version("0.1.0", "0.1.0"))
        self.assertFalse(is_newer_version("0.0.9", "0.1.0"))
        self.assertEqual(parse_semver("v1.2.3")[:3], (1, 2, 3))

    def test_pick_apk_asset(self) -> None:
        rel = {
            "assets": [
                {"name": "notes.txt", "browser_download_url": "https://example.com/notes.txt"},
                {"name": "NoteComplete-Companion-v0.2.0.apk", "browser_download_url": "https://example.com/app.apk"},
            ]
        }
        apk = pick_apk_asset(rel)
        self.assertIsNotNone(apk)
        assert apk is not None
        self.assertTrue(apk["browser_download_url"].endswith(".apk"))


class TestCompanionServer(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.rt = CompanionRuntime(
            workspace=f"{self._tmp.name}/ws",
            data_dir=f"{self._tmp.name}/data",
            bind="127.0.0.1",
            port=0,
            require_auth=True,
        )
        self.srv = CompanionServer(self.rt)
        _, self.port = self.srv.start(blocking=False)
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self) -> None:
        self.srv.stop()
        self._tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None, token: str = "") -> tuple[int, dict]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_auth_pairing_and_revocation(self) -> None:
        status, _ = self._req("GET", "/environment")
        self.assertEqual(status, 401)

        code = self.rt.create_pair_code()["code"]
        status, paired = self._req("POST", "/pair", {"code": code, "deviceName": "iPad Pro", "transport": "bluetooth"})
        self.assertEqual(status, 200)
        token = paired["token"]
        device_id = paired["deviceId"]

        status, env = self._req("GET", "/environment", token=token)
        self.assertEqual(status, 200)
        self.assertTrue(env["ready"])
        self.assertTrue(env["capabilities"]["codeRunner"])

        status, _ = self._req("DELETE", f"/devices/{device_id}", token=token)
        self.assertEqual(status, 200)
        status, _ = self._req("GET", "/environment", token=token)
        self.assertEqual(status, 401)

    def test_workspace_sandbox_and_files(self) -> None:
        code = self.rt.create_pair_code()["code"]
        _, paired = self._req("POST", "/pair", {"code": code})
        token = paired["token"]

        status, _ = self._req("PUT", "/files/content", {"path": "notes/test.md", "content": "hello"}, token=token)
        self.assertEqual(status, 200)
        status, read_res = self._req("GET", "/files/content?path=notes/test.md", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(read_res["content"], "hello")

        status, _ = self._req("GET", "/files/content?path=../../etc/passwd", token=token)
        self.assertEqual(status, 403)

    def test_code_runner_and_office_templates(self) -> None:
        code = self.rt.create_pair_code()["code"]
        _, paired = self._req("POST", "/pair", {"code": code})
        token = paired["token"]

        status, run = self._req("POST", "/code/run", {"language": "python", "source": "print(6 * 7)"}, token=token)
        self.assertEqual(status, 200)
        self.assertTrue(run["ok"])
        self.assertEqual(run["stdout"].strip(), "42")

        status, tpl = self._req("GET", "/office/template?ext=docx", token=token)
        self.assertEqual(status, 200)
        raw = base64.b64decode(tpl["bytesBase64"])
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            self.assertIn("word/document.xml", zf.namelist())

        status, bt = self._req("GET", "/bluetooth/descriptor")
        self.assertEqual(status, 200)
        self.assertIn("serviceUuid", bt)
        self.assertEqual(len(bt["pairCode"]), 6)

    def test_session_and_secret_redaction(self) -> None:
        self.assertNotIn("sk-secret1234567890", redact_secrets("key=sk-secret1234567890"))
        code = self.rt.create_pair_code()["code"]
        _, paired = self._req("POST", "/pair", {"code": code})
        token = paired["token"]

        status, sess = self._req("POST", "/sessions", {"provider": "shell", "prompt": "echo ok-companion"}, token=token)
        self.assertEqual(status, 201)
        sid = sess["id"]
        for _ in range(30):
            _, cur = self._req("GET", f"/sessions/{sid}", token=token)
            if cur["status"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(cur["status"], "completed")
        self.assertIn("ok-companion", cur["output"])

    def test_start_idempotent_and_localhost_service_stop(self) -> None:
        # Calling start() again while running should be a no-op returning same bind/port
        bind, port = self.srv.start(blocking=False)
        self.assertEqual(port, self.port)
        self.assertTrue(self.srv.running)

        called = {"stop": False}
        self.srv._on_stop = lambda: called.__setitem__("stop", True)

        # POST /service/stop from localhost succeeds without bearer token even when require_auth=True
        status, res = self._req("POST", "/service/stop")
        self.assertEqual(status, 200)
        self.assertTrue(res["ok"])
        for _ in range(30):
            if not self.srv.running:
                break
            time.sleep(0.05)
        self.assertTrue(called["stop"])
        self.assertFalse(self.srv.running)


if __name__ == "__main__":
    unittest.main()
