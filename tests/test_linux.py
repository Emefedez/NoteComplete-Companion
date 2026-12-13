import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.linux import LinuxServer, call, local_key
from backend.server import CompanionRuntime


class LinuxTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.key = local_key(tmp.name)
        runtime = CompanionRuntime(data_dir=tmp.name, workspace=tmp.name)
        self.server = LinuxServer(runtime, self.key, ("127.0.0.1", 0))
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def invoke(self, name, *args):
        return call(self.key, name, *args, address=self.server.server_address)

    def test_auth_and_commands(self):
        with self.assertRaises(PermissionError):
            call(os.urandom(32), "ping", address=self.server.server_address)
        self.assertTrue(self.invoke("ping"))
        with self.assertRaises(RuntimeError):
            self.invoke("_save_state")
        self.assertEqual(self.invoke("run_terminal", "printf hello")["stdout"], "hello")
        self.assertEqual(self.invoke("providers")[0]["cli"], "agy")
        self.assertTrue(self.invoke("shutdown"))

    @patch("backend.linux.sys.stdin")
    @patch("backend.linux.subprocess.Popen")
    def test_interactive_login(self, popen, stdin):
        stdin.isatty.return_value = True
        popen.return_value.poll.return_value = None
        with self.assertRaises(RuntimeError):
            self.invoke("login", "not-an-agent")
        self.invoke("login", "antigravity")
        popen.assert_called_once_with(["bash", "/opt/nc/agent", "antigravity"])
        with self.assertRaisesRegex(RuntimeError, "busy"):
            self.invoke("shutdown")
        self.invoke("force_stop")
        popen.return_value.kill.assert_called_once()
