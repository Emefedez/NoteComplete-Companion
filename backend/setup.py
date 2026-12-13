"""Transfer a one-use installer through loopback without storage permissions."""
import base64
import hashlib
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from backend.linux import local_key

ROOT = Path(__file__).resolve().parents[1] / "linux-bootstrap"


def installer(directory):
    package = base64.b64encode((ROOT / "runtime.zip").read_bytes()).decode()
    key = base64.b64encode(local_key(directory)).decode()
    return (f'''set -eu
umask 077
mkdir -p "$HOME/.notecomplete"
echo {package} | base64 -d > "$HOME/.notecomplete/runtime.zip"
echo {key} | base64 -d > "$HOME/.notecomplete/key"
''' + (ROOT / "setup-linux-env.sh").read_text()).encode()


def setup_command(directory, lifetime=300):
    payload = installer(directory)
    route = "/" + secrets.token_urlsafe(24)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != route:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            self.server.sent = True

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 1
    server.sent = False
    url = f"http://127.0.0.1:{server.server_port}{route}"
    digest = hashlib.sha256(payload).hexdigest()

    def serve():
        until = time.monotonic() + lifetime
        with server:
            while not server.sent and time.monotonic() < until:
                server.handle_request()

    threading.Thread(target=serve, daemon=True).start()
    return (f'(f=$(mktemp) && trap \'rm -f "$f"\' EXIT && curl -fsSLo "$f" {url} '
            f'&& echo "{digest}  $f" | sha256sum -c - && bash "$f")')
