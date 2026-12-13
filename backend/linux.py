"""Private, authenticated Android to Termux bridge.

The Android app owns pairing and the public API. The Debian process owns
the Linux workspace and tools. Only JSON and named operations cross the
loopback socket. In particular never unpickle input from another process.
"""
from __future__ import annotations

import hmac
import json
import secrets
import socket
import socketserver
import subprocess
import sys
import struct
import threading
from pathlib import Path

ADDRESS = ("127.0.0.1", 41240)
OPERATIONS = {
    "providers", "environment", "run_terminal", "run_code", "r_eval", "r_status",
    "office_status", "office_convert", "list_files", "read_file", "write_file",
    "git_status", "create_session", "stop_session", "get_session", "list_sessions", "delete_session",
}
LIMIT = 36 * 1024 * 1024


def _read(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ConnectionError("Linux connection closed")
    return data


def _send(sock, key, challenge, message):
    data = json.dumps(message, ensure_ascii=False).encode()
    if len(data) > LIMIT:
        raise ValueError("Linux message too large")
    sock.sendall(struct.pack("!I", len(data)) + hmac.digest(key, challenge + data, "sha256") + data)


def _receive(stream, key, challenge):
    size, = struct.unpack("!I", _read(stream, 4))
    if size > LIMIT:
        raise ValueError("Linux message too large")
    signature = _read(stream, 32)
    data = _read(stream, size)
    if not hmac.compare_digest(signature, hmac.digest(key, challenge + data, "sha256")):
        raise PermissionError("Run Linux setup again to reconnect Companion")
    return json.loads(data)


def call(key, operation, *args, address=ADDRESS, **kwargs):
    with socket.create_connection(address, timeout=1) as sock, sock.makefile("rb") as stream:
        nonce = secrets.token_bytes(32)
        sock.sendall(nonce)
        challenge = _read(stream, 32)
        if not hmac.compare_digest(_read(stream, 32), hmac.digest(key, b"server" + nonce + challenge, "sha256")):
            raise PermissionError("Unrecognized Linux runtime")
        sock.settimeout(120)
        _send(sock, key, b"request" + challenge, [operation, args, kwargs])
        reply = _receive(stream, key, b"reply" + nonce)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["result"]


class LinuxServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, runtime, key, address=ADDRESS):
        self.runtime, self.key = runtime, key
        self.lock = threading.Lock()
        self.busy = 0
        self.agent = None
        self.closing = False
        super().__init__(address, LinuxHandler)


class LinuxHandler(socketserver.StreamRequestHandler):
    timeout = 5

    def handle(self):
        srv = self.server
        try:
            nonce = _read(self.rfile, 32)
            challenge = secrets.token_bytes(32)
            self.request.sendall(challenge + hmac.digest(srv.key, b"server" + nonce + challenge, "sha256"))
            operation, args, kwargs = _receive(self.rfile, srv.key, b"request" + challenge)
        except (OSError, ValueError):
            return
        try:
            with srv.lock:
                if srv.closing:
                    raise RuntimeError("Linux is shutting down")
                if operation == "force_stop":
                    srv.closing = True
                    if srv.agent and srv.agent.poll() is None:
                        srv.agent.kill()
                    for session in srv.runtime.list_sessions():
                        if session["status"] == "running":
                            srv.runtime.stop_session(session["id"])
                elif operation == "shutdown":
                    if srv.busy or (srv.agent and srv.agent.poll() is None) or any(s["status"] == "running" for s in srv.runtime.list_sessions()):
                        raise RuntimeError("Linux is busy. Finish active work before stopping.")
                    srv.closing = True
                srv.busy += 1
            try:
                if operation == "ping":
                    result = True
                elif operation in ("shutdown", "force_stop"):
                    result = True
                elif operation == "login":
                    if len(args) != 1 or args[0] not in ("antigravity", "claude", "codex", "opencode", "gemini"):
                        raise ValueError("Unknown agent")
                    if not sys.stdin.isatty():
                        raise RuntimeError("Run setup again in a Termux terminal")
                    with srv.lock:
                        if srv.agent and srv.agent.poll() is None:
                            raise RuntimeError("Finish the current login in Termux first")
                        srv.agent = subprocess.Popen(["bash", "/opt/nc/agent", args[0]])
                    result = True
                elif operation in OPERATIONS:
                    result = getattr(srv.runtime, operation)(*args, **kwargs)
                else:
                    raise ValueError("Unknown Linux operation")
                reply = {"result": result}
            finally:
                with srv.lock:
                    srv.busy -= 1
        except Exception as exc:
            reply = {"error": str(exc)}
        try:
            _send(self.request, srv.key, b"reply" + nonce, reply)
        finally:
            if operation in ("shutdown", "force_stop") and srv.closing:
                srv.shutdown()


def local_key(directory):
    path = Path(directory) / "linux.key"
    if not path.exists():
        try:
            with path.open("xb") as f:
                f.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError("Invalid Linux key")
    return key


def control_token(directory):
    return hmac.digest(local_key(directory), b"companion-control", "sha256").hex()


def attach(runtime):
    """Route both on-device controls and paired requests to the same workspace."""
    key = local_key(runtime.data_dir)
    def route(name):
        local = getattr(runtime, name)
        def run(*args, **kwargs):
            if name in ("environment", "office_status"):
                runtime.euro_office_url = runtime._read_state().get("euro_office_url", runtime.euro_office_url)
            try:
                result = call(key, name, *args, **kwargs)
            except ConnectionRefusedError:
                if name not in ("environment", "providers", "list_sessions", "office_status", "r_status"):
                    raise RuntimeError("Start Linux in Companion first")
                return local(*args, **kwargs)
            if name == "environment":
                result["linuxFlavor"] = "Debian · PRoot"
                result["platform"] = "android"
                from backend.server import _detect_lan_ips
                result["addresses"]["lan"] = [f"http://{ip}:{runtime.port}" for ip in _detect_lan_ips()]
                result["capabilities"]["euroOfficeLive"] = bool(runtime.euro_office_url)
            elif name == "office_status" and runtime.euro_office_url:
                result["documentServerUrl"] = runtime.euro_office_url
            return result
        return run
    for name in OPERATIONS:
        setattr(runtime, name, route(name))


def main():
    from backend.server import CompanionRuntime
    key = Path("/opt/nc/key").read_bytes()
    if len(key) != 32:
        raise ValueError("Run setup from Companion first")
    with LinuxServer(CompanionRuntime(), key) as server:
        print("Linux ready. Agent installs and sign-in will appear here. Stop safely from Companion.", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
