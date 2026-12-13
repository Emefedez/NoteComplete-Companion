#!/usr/bin/env python3
"""
NoteComplete Companion — Android Linux Agent, Euro-Office, Code & R Runtime Server.

Exposes the unified NoteComplete Agent Runtime API plus remote desktop capabilities
(Euro-Office conversion/templates/proxy, multi-language Code Runner, R Bridge,
interactive Terminal, Bluetooth discovery descriptor, and 6-digit device pairing).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from updater import check_for_updates
from version import APP_NAME, APP_VERSION, DEFAULT_BIND, DEFAULT_PORT, PROTOCOL_VERSION

BT_SERVICE_UUID = "9c4a7b20-5e3d-4f10-9a81-6e2b4d8f0c11"


def default_home() -> Path:
    """App-private writable directory. Path.home() raises on Android (no passwd entry)."""
    for key in ("COMPANION_HOME", "ANDROID_PRIVATE", "ANDROID_ARGUMENT"):
        value = os.environ.get(key)
        if value:
            path = Path(value)
            try:
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                continue
    try:
        return Path.home()
    except Exception:
        return Path(tempfile.gettempdir())

PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "antigravity",
        "name": "Google Antigravity",
        "cli": "agy",
        "installCommand": "Google Antigravity CLI for Linux",
        "loginCommand": "agy login --no-browser",
        "capabilities": {"terminal": True, "sessions": True, "streaming": True, "files": True},
    },
    {
        "id": "claude",
        "name": "Claude Code",
        "cli": "claude",
        "installCommand": "npm install -g @anthropic-ai/claude-code",
        "loginCommand": "claude auth login",
        "capabilities": {"terminal": True, "sessions": True, "streaming": True, "files": True},
    },
    {
        "id": "codex",
        "name": "Codex CLI",
        "cli": "codex",
        "installCommand": "npm install -g @openai/codex",
        "loginCommand": "codex login --device-auth",
        "capabilities": {"terminal": True, "sessions": True, "streaming": True, "files": True},
    },
    {
        "id": "opencode",
        "name": "OpenCode",
        "cli": "opencode",
        "installCommand": "npm install -g opencode-ai",
        "loginCommand": "opencode auth login",
        "capabilities": {"terminal": True, "sessions": True, "streaming": True, "files": True},
    },
    {
        "id": "gemini",
        "name": "Gemini CLI",
        "cli": "gemini",
        "installCommand": "npm install -g @google/gemini-cli",
        "loginCommand": "gemini",
        "capabilities": {"terminal": True, "sessions": True, "streaming": True, "files": True},
    },
    {
        "id": "shell",
        "name": "Linux Shell",
        "cli": "sh",
        "installCommand": "",
        "loginCommand": "",
        "capabilities": {"terminal": True, "sessions": True, "streaming": True, "files": True},
    },
]

SECRET_PATTERNS = [
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{12,})\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b(AIza[0-9A-Za-z_-]{20,})\b"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,})\b"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._-]{12,}", re.I), r"\1[REDACTED_TOKEN]"),
    (
        re.compile(r"((?:API_KEY|TOKEN|SECRET|PASSWORD)\s*=\s*)[^\s\"']+", re.I),
        r"\1[REDACTED]",
    ),
]


def redact_secrets(text: str) -> str:
    out = str(text or "")
    for pat, repl in SECRET_PATTERNS:
        out = pat.sub(repl, out)
    return out


def _detect_lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            ips.append(ip)
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


_versions = {}


def _tool_version(binary: str, flag: str = "--version") -> str:
    key = binary, flag
    cached = _versions.get(key)
    if cached and time.monotonic() - cached[0] < 120:
        return cached[1]
    result = _probe_version(binary, flag)
    if result:
        _versions[key] = time.monotonic(), result
    return result


def _probe_version(binary, flag):
    path = shutil.which(binary)
    if not path:
        return ""
    try:
        res = subprocess.run(
            [path, flag],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        line = (res.stdout or res.stderr or "").strip().splitlines()
        return line[0][:120] if line else "installed"
    except Exception:
        return "installed"


def _detect_linux_flavor() -> str:
    if os.environ.get("TERMUX_VERSION") or "/com.termux/" in os.environ.get("PREFIX", ""):
        return "termux"
    if os.environ.get("PROOT_TMP_DIR") or Path("/etc/alpine-release").exists():
        return "proot-alpine"
    if "ANDROID_ROOT" in os.environ or "ANDROID_DATA" in os.environ:
        return "android-userspace"
    return f"native-{platform.system().lower()}"


def _make_blank_ooxml(ext: str) -> bytes:
    """Create a minimal valid blank .docx, .xlsx, or .pptx archive in memory."""
    ext = ext.lower().lstrip(".")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if ext == "docx":
            zf.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                "</Types>",
            )
            zf.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                "</Relationships>",
            )
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                "<w:body><w:p><w:r><w:t></w:t></w:r></w:p></w:body></w:document>",
            )
        elif ext == "xlsx":
            zf.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>",
            )
            zf.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                "</Relationships>",
            )
            zf.writestr(
                "xl/workbook.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>',
            )
            zf.writestr(
                "xl/_rels/workbook.xml.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                "</Relationships>",
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
            )
        else:
            zf.writestr(
                "[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                "</Types>",
            )
            zf.writestr(
                "_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
                "</Relationships>",
            )
            zf.writestr(
                "ppt/presentation.xml",
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>',
            )
    return buf.getvalue()


class CompanionRuntime:
    """Thread-safe runtime state for sessions, devices, files, code, R, and Euro-Office."""

    def __init__(
        self,
        workspace: str | Path | None = None,
        data_dir: str | Path | None = None,
        port: int = DEFAULT_PORT,
        bind: str = DEFAULT_BIND,
        require_auth: bool = False,
        euro_office_url: str = "",
    ) -> None:
        self.workspace = Path(workspace or os.environ.get("COMPANION_WORKSPACE") or default_home() / "notecomplete-workspace").resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(data_dir or os.environ.get("COMPANION_DATA_DIR") or default_home() / ".notecomplete-companion").resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.port = int(port)
        self.bind = bind
        self.require_auth = require_auth
        self.euro_office_url = euro_office_url or os.environ.get("EURO_OFFICE_URL", "")
        self.bluetooth_enabled = True
        self.auto_start = True
        self.auto_boot = True
        self.dark_mode = True
        self.device_name = socket.gethostname() or "Android Companion"

        self._lock = threading.RLock()
        self._sessions: dict[str, dict[str, Any]] = {}
        self._procs: dict[str, subprocess.Popen[str]] = {}
        self._pairing: dict[str, dict[str, Any]] = {}
        self._devices: dict[str, dict[str, Any]] = {}
        self._state_file = self.data_dir / "state.json"
        self._prefs_file = self.data_dir / "preferences.json"
        self._load_state()
        self.android = "ANDROID_ARGUMENT" in os.environ
        if self.android:
            from backend.linux import attach, control_token
            self.require_auth = True
            self.control = "Bearer " + control_token(self.data_dir)
            attach(self)

    def _read_state(self):
        data = json.loads(self._state_file.read_text()) if self._state_file.exists() else {}
        if self._prefs_file.exists():
            data.update(json.loads(self._prefs_file.read_text()))
        return data

    def save_preferences(self):
        prefs = {name: getattr(self, name) for name in ("auto_start", "auto_boot", "dark_mode", "euro_office_url")}
        tmp = self._prefs_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(prefs))
        tmp.replace(self._prefs_file)

    def _load_state(self) -> None:
        try:
            data = self._read_state()
            self._devices = data.get("devices") or {}
            saved_sessions = data.get("sessions") or {}
            for sid, sess in saved_sessions.items():
                if sess.get("status") == "running":
                    sess["status"] = "stopped"
                self._sessions[sid] = sess
            if data.get("euro_office_url") and not self.euro_office_url:
                self.euro_office_url = data["euro_office_url"]
            if "auto_start" in data:
                self.auto_start = bool(data["auto_start"])
            if "auto_boot" in data:
                self.auto_boot = bool(data["auto_boot"])
            if "dark_mode" in data:
                self.dark_mode = bool(data["dark_mode"])
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            tmp = self._state_file.with_suffix(".tmp")
            payload = {
                "devices": self._devices,
                "sessions": {k: v for k, v in list(self._sessions.items())[-100:]},
                "euro_office_url": self.euro_office_url,
                "auto_start": self.auto_start,
                "auto_boot": self.auto_boot,
                "dark_mode": self.dark_mode,
            }
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp, self._state_file)
        except Exception:
            pass

    # --- Pairing & Auth ---

    def create_pair_code(self, ttl_sec: int = 300) -> dict[str, Any]:
        with self._lock:
            code = f"{secrets.randbelow(1_000_000):06d}"
            expires_at = time.time() + ttl_sec
            self._pairing[code] = {"code": code, "expiresAt": expires_at}
            return {
                "code": code,
                "expiresAt": int(expires_at * 1000),
                "ttlSec": ttl_sec,
            }

    def pair_device(self, code: str, device_name: str = "NoteComplete Client", transport: str = "lan") -> dict[str, Any] | None:
        with self._lock:
            entry = self._pairing.get(str(code or "").strip())
            if not entry or entry["expiresAt"] < time.time():
                self._pairing.pop(str(code or "").strip(), None)
                return None
            self._pairing.pop(str(code).strip(), None)
            device_id = f"dev_{uuid.uuid4().hex[:10]}"
            token = f"nc_{secrets.token_urlsafe(24)}"
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            record = {
                "id": device_id,
                "name": str(device_name or "NoteComplete Client")[:80],
                "transport": str(transport or "lan"),
                "tokenHash": token_hash,
                "pairedAt": int(time.time() * 1000),
                "lastSeen": int(time.time() * 1000),
            }
            self._devices[device_id] = record
            self._save_state()
            return {"deviceId": device_id, "token": token, "device": self._public_device(record)}

    def _public_device(self, rec: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in rec.items() if k != "tokenHash"}

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            devices = self._read_state().get("devices", {}) if self.android else self._devices
            return [self._public_device(d) for d in devices.values()]

    def revoke_device(self, device_id: str) -> bool:
        with self._lock:
            removed = self._devices.pop(device_id, None) is not None
            if removed:
                self._save_state()
            return removed

    def is_authorized(self, auth_header: str, remote_addr: str) -> bool:
        if remote_addr in ("127.0.0.1", "::1", "localhost") and not self.require_auth:
            return True
        if not self.require_auth and not self._devices:
            return True
        token = ""
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
        if not token:
            return False
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            for rec in self._devices.values():
                if hmac.compare_digest(rec.get("tokenHash", ""), token_hash):
                    rec["lastSeen"] = int(time.time() * 1000)
                    return True
        return False

    # --- Environment & Providers ---

    def environment(self) -> dict[str, Any]:
        flavor = _detect_linux_flavor()
        soffice = shutil.which("soffice") or shutil.which("libreoffice") or ""
        rscript = shutil.which("Rscript") or ""
        disk = shutil.disk_usage(self.workspace)
        return {
            "id": "companion-android",
            "label": "Companion",
            "appName": APP_NAME,
            "version": APP_VERSION,
            "protocolVersion": PROTOCOL_VERSION,
            "platform": "android" if "android" in flavor or flavor in ("termux", "proot-alpine") else platform.system().lower(),
            "linuxFlavor": flavor,
            "hostname": self.device_name,
            "workspace": str(self.workspace),
            "ready": True,
            "tools": {
                "git": _tool_version("git"),
                "python": _tool_version("python3") or _tool_version("python"),
                "node": _tool_version("node"),
                "npm": _tool_version("npm"),
                "r": _tool_version("Rscript"),
                "libreoffice": _tool_version("soffice") or _tool_version("libreoffice"),
            },
            "capabilities": {
                "agents": True,
                "terminal": True,
                "files": True,
                "git": bool(shutil.which("git")),
                "codeRunner": True,
                "rBridge": bool(rscript),
                "euroOffice": bool(soffice or self.euro_office_url),
                "euroOfficeLive": bool(self.euro_office_url),
                "bluetoothBootstrap": self.bluetooth_enabled,
            },
            "storage": {
                "freeMB": round(disk.free / (1024 * 1024), 1),
                "totalMB": round(disk.total / (1024 * 1024), 1),
            },
            "addresses": {
                "localhost": f"http://127.0.0.1:{self.port}",
                "lan": [f"http://{ip}:{self.port}" for ip in _detect_lan_ips()],
            },
        }

    def providers(self) -> list[dict[str, Any]]:
        out = []
        for p in PROVIDERS:
            bin_path = shutil.which(p["cli"]) or ""
            out.append(
                {
                    **p,
                    "installed": bool(bin_path),
                    "path": bin_path,
                    "status": "installed" if bin_path else "available",
                }
            )
        return out

    def bluetooth_descriptor(self) -> dict[str, Any]:
        lan_ips = _detect_lan_ips()
        pair = self.create_pair_code(ttl_sec=300)
        return {
            "serviceUuid": BT_SERVICE_UUID,
            "deviceName": self.device_name,
            "appVersion": APP_VERSION,
            "port": self.port,
            "pairCode": pair["code"],
            "expiresAt": pair["expiresAt"],
            "endpoints": [f"http://{ip}:{self.port}" for ip in lan_ips] + [f"http://127.0.0.1:{self.port}"],
            "transports": ["localhost", "lan", "wifi-direct", "bluetooth-bootstrap"],
            "capabilities": self.environment()["capabilities"],
        }

    # --- Sessions ---

    def list_sessions(self) -> list[dict[str, Any]]:
        with self._lock:
            return sorted(self._sessions.values(), key=lambda s: s.get("startedAt", 0), reverse=True)

    def get_session(self, sid: str) -> dict[str, Any] | None:
        with self._lock:
            return self._sessions.get(sid)

    def create_session(
        self,
        provider: str,
        prompt: str = "",
        command: list[str] | None = None,
        cwd: str | None = None,
    ) -> dict[str, Any]:
        work_dir = self._safe_path(cwd or "")
        sid = f"sess_{uuid.uuid4().hex[:10]}"
        now = int(time.time() * 1000)

        if command and isinstance(command, list):
            argv = [str(x) for x in command]
        elif provider == "shell":
            argv = ["sh", "-lc", prompt or "echo ready"]
        else:
            pdef = next((p for p in PROVIDERS if p["id"] == provider), None)
            cli = pdef["cli"] if pdef else provider
            if not shutil.which(cli):
                raise FileNotFoundError(f"Provider CLI '{cli}' is not installed")
            if provider == "claude":
                argv = [cli, "-p", prompt]
            elif provider == "codex":
                argv = [cli, "exec", prompt]
            elif provider in ("gemini", "antigravity"):
                argv = [cli, "-p", prompt]
            else:
                argv = [cli, prompt] if prompt else [cli]

        session: dict[str, Any] = {
            "id": sid,
            "provider": provider,
            "prompt": redact_secrets(prompt),
            "cwd": str(work_dir),
            "status": "running",
            "pid": None,
            "exitCode": None,
            "startedAt": now,
            "endedAt": None,
            "output": "",
        }
        with self._lock:
            self._sessions[sid] = session
            self._save_state()

        def _runner() -> None:
            try:
                proc = subprocess.Popen(
                    argv,
                    cwd=str(work_dir),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                )
                with self._lock:
                    self._procs[sid] = proc
                    session["pid"] = proc.pid
                chunks: list[str] = []
                assert proc.stdout is not None
                for line in proc.stdout:
                    chunks.append(redact_secrets(line))
                    with self._lock:
                        session["output"] = "".join(chunks)[-64000:]
                proc.stdout.close()
                rc = proc.wait()
                with self._lock:
                    self._procs.pop(sid, None)
                    session["exitCode"] = rc
                    if session["status"] == "running":
                        session["status"] = "completed" if rc == 0 else "failed"
                    session["endedAt"] = int(time.time() * 1000)
                    self._save_state()
            except Exception as exc:
                with self._lock:
                    self._procs.pop(sid, None)
                    session["output"] += f"\n[error] {redact_secrets(str(exc))}\n"
                    session["status"] = "failed"
                    session["exitCode"] = -1
                    session["endedAt"] = int(time.time() * 1000)
                    self._save_state()

        threading.Thread(target=_runner, daemon=True).start()
        return session

    def stop_session(self, sid: str) -> dict[str, Any] | None:
        with self._lock:
            sess = self._sessions.get(sid)
            if not sess:
                return None
            proc = self._procs.get(sid)
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
            sess["status"] = "stopped"
            sess["endedAt"] = int(time.time() * 1000)
            self._save_state()
            return sess

    def delete_session(self, sid: str) -> bool:
        self.stop_session(sid)
        with self._lock:
            ok = self._sessions.pop(sid, None) is not None
            if ok:
                self._save_state()
            return ok

    # --- Files & Git ---

    def _safe_path(self, rel: str = "") -> Path:
        clean = str(rel or "").lstrip("/\\")
        target = (self.workspace / clean).resolve()
        if target != self.workspace and self.workspace not in target.parents:
            raise PermissionError("Path escapes Companion workspace")
        return target

    def list_files(self, rel: str = "") -> list[dict[str, Any]]:
        base = self._safe_path(rel)
        if not base.exists() or not base.is_dir():
            return []
        entries = []
        for child in sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if child.name.startswith("."):
                continue
            stat = child.stat()
            entries.append(
                {
                    "name": child.name,
                    "path": str(child.relative_to(self.workspace)),
                    "isDir": child.is_dir(),
                    "size": stat.st_size,
                    "mtime": int(stat.st_mtime * 1000),
                }
            )
        return entries

    def read_file(self, rel: str) -> str:
        target = self._safe_path(rel)
        return target.read_text(encoding="utf-8", errors="replace")

    def write_file(self, rel: str, content: str) -> dict[str, Any]:
        target = self._safe_path(rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(tmp, target)
        return {"path": str(target.relative_to(self.workspace)), "bytes": target.stat().st_size}

    def git_status(self, rel: str = "") -> dict[str, Any]:
        target = self._safe_path(rel)
        if not shutil.which("git"):
            return {"available": False, "detail": "git not installed"}
        res = subprocess.run(
            ["git", "status", "--porcelain=v1", "--branch"],
            cwd=str(target),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode != 0:
            return {"available": True, "isRepo": False, "detail": res.stderr.strip()}
        lines = res.stdout.splitlines()
        branch = lines[0].replace("## ", "") if lines else ""
        changes = lines[1:] if len(lines) > 1 else []
        return {"available": True, "isRepo": True, "branch": branch, "changes": changes}

    # --- Code Runner & R Bridge ---

    def run_code(self, language: str, source: str, timeout: int = 20) -> dict[str, Any]:
        lang = str(language or "python").lower().strip()
        src = str(source or "")
        t0 = time.time()
        with tempfile.TemporaryDirectory(prefix="nc-code-") as td:
            td_path = Path(td)
            if lang in ("py", "python", "python3"):
                f = td_path / "main.py"
                f.write_text(src, encoding="utf-8")
                cmd = [shutil.which("python3") or "python3", str(f)]
            elif lang in ("js", "javascript", "node"):
                node = shutil.which("node")
                if not node:
                    return {"ok": False, "stdout": "", "stderr": "Node.js is not installed in Companion.", "exitCode": 127}
                f = td_path / "main.mjs"
                f.write_text(src, encoding="utf-8")
                cmd = [node, str(f)]
            elif lang in ("sh", "bash", "shell"):
                f = td_path / "main.sh"
                f.write_text(src, encoding="utf-8")
                cmd = [shutil.which("bash") or "sh", str(f)]
            elif lang in ("r", "rscript"):
                rbin = shutil.which("Rscript")
                if not rbin:
                    return {"ok": False, "stdout": "", "stderr": "Rscript is not installed in Companion.", "exitCode": 127}
                f = td_path / "main.R"
                f.write_text(src, encoding="utf-8")
                cmd = [rbin, str(f)]
            else:
                return {"ok": False, "stdout": "", "stderr": f"Unsupported language: {lang}", "exitCode": 2}
            try:
                res = subprocess.run(cmd, cwd=str(self.workspace), capture_output=True, text=True, timeout=timeout, check=False)
                return {
                    "ok": res.returncode == 0,
                    "stdout": redact_secrets(res.stdout),
                    "stderr": redact_secrets(res.stderr),
                    "exitCode": res.returncode,
                    "durationMs": int((time.time() - t0) * 1000),
                }
            except subprocess.TimeoutExpired:
                return {"ok": False, "stdout": "", "stderr": f"Execution timed out after {timeout}s", "exitCode": 124}

    def r_status(self) -> dict[str, Any]:
        rbin = shutil.which("Rscript") or ""
        return {
            "available": bool(rbin),
            "rscript": rbin,
            "version": _tool_version("Rscript"),
            "via": "companion",
        }

    def r_eval(self, code: str, figure: bool = False, width: int = 800, height: int = 500) -> dict[str, Any]:
        rbin = shutil.which("Rscript")
        if not rbin:
            return {"ok": False, "error": "Rscript is not installed in Companion Linux environment."}
        with tempfile.TemporaryDirectory(prefix="nc-r-") as td:
            td_path = Path(td)
            png_path = td_path / "plot.png"
            script_path = td_path / "run.R"
            if figure:
                wrapped = (
                    f'png("{png_path.as_posix()}", width={int(width)}, height={int(height)}, res=110)\n'
                    f"{code}\n"
                    "dev.off()\n"
                )
            else:
                wrapped = code
            script_path.write_text(wrapped, encoding="utf-8")
            res = subprocess.run([rbin, str(script_path)], cwd=str(self.workspace), capture_output=True, text=True, timeout=30, check=False)
            out: dict[str, Any] = {
                "ok": res.returncode == 0,
                "stdout": redact_secrets(res.stdout),
                "stderr": redact_secrets(res.stderr),
                "exitCode": res.returncode,
            }
            if figure and png_path.exists() and png_path.stat().st_size > 0:
                out["pngBase64"] = base64.b64encode(png_path.read_bytes()).decode("ascii")
            return out

    # --- Euro-Office Bridge ---

    def office_status(self) -> dict[str, Any]:
        soffice = shutil.which("soffice") or shutil.which("libreoffice") or ""
        live = bool(self.euro_office_url)
        installed = bool(soffice or live)
        return {
            "state": "ready" if installed else "available",
            "installed": installed,
            "via": "companion",
            "libreoffice": soffice,
            "documentServerUrl": self.euro_office_url,
            "formats": ["docx", "xlsx", "pptx", "odt", "ods", "odp", "rtf", "pdf"],
            "detail": (
                "Euro-Office Document Server connected"
                if live
                else ("LibreOffice headless converter ready" if soffice else "Install LibreOffice or set Document Server URL in Companion Settings")
            ),
        }

    def office_template(self, ext: str = "docx") -> dict[str, Any]:
        clean = str(ext or "docx").lower().lstrip(".")
        if clean not in ("docx", "xlsx", "pptx"):
            clean = "docx"
        raw = _make_blank_ooxml(clean)
        return {
            "ok": True,
            "ext": clean,
            "bytesBase64": base64.b64encode(raw).decode("ascii"),
        }

    def office_convert(self, name: str, bytes_b64: str, target_ext: str = "pdf") -> dict[str, Any]:
        soffice = shutil.which("soffice") or shutil.which("libreoffice")
        if not soffice:
            return {"ok": False, "error": "LibreOffice (soffice) is not installed in Companion."}
        raw = base64.b64decode(bytes_b64)
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name or "document.docx").name)
        target = re.sub(r"[^a-z0-9]", "", str(target_ext or "pdf").lower()) or "pdf"
        with tempfile.TemporaryDirectory(prefix="nc-office-") as td:
            td_path = Path(td)
            src_path = td_path / safe_name
            src_path.write_bytes(raw)
            res = subprocess.run(
                [soffice, "--headless", "--convert-to", target, "--outdir", str(td_path), str(src_path)],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
            out_path = td_path / f"{src_path.stem}.{target}"
            if res.returncode != 0 or not out_path.exists():
                return {"ok": False, "error": (res.stderr or res.stdout or "Conversion failed").strip()}
            return {
                "ok": True,
                "name": out_path.name,
                "ext": target,
                "bytesBase64": base64.b64encode(out_path.read_bytes()).decode("ascii"),
            }

    def run_terminal(self, command: str) -> dict[str, Any]:
        res = subprocess.run(
            ["sh", "-lc", command],
            cwd=str(self.workspace),
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        return {
            "ok": res.returncode == 0,
            "stdout": redact_secrets(res.stdout),
            "stderr": redact_secrets(res.stderr),
            "exitCode": res.returncode,
        }


def make_handler(runtime: CompanionRuntime, on_stop: Callable[[], None] | None = None):
    class CompanionHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 25 * 1024 * 1024))
            return json.loads(raw.decode("utf-8") or "{}")

        def _check_auth(self, path: str) -> bool:
            if runtime.android and self.client_address[0] == "127.0.0.1" and self.headers.get("Authorization") == runtime.control:
                return True
            if path in ("/health", "/pair") or (path == "/bluetooth/descriptor" and not runtime.android):
                return True
            if runtime.is_authorized(self.headers.get("Authorization", ""), self.client_address[0]):
                return True
            self._send_json(401, {"error": "Unauthorized. Pair this device first."})
            return False

        def do_OPTIONS(self) -> None:
            self._send_json(204, {})

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            qs = parse_qs(parsed.query)
            if not self._check_auth(path):
                return
            try:
                if path == "/health":
                    self._send_json(200, {"ok": True, "app": APP_NAME, "version": APP_VERSION, "protocol": PROTOCOL_VERSION})
                elif path == "/environment":
                    self._send_json(200, runtime.environment())
                elif path == "/providers":
                    self._send_json(200, {"providers": runtime.providers()})
                elif path == "/sessions":
                    self._send_json(200, {"sessions": runtime.list_sessions()})
                elif path.startswith("/sessions/"):
                    sid = path.split("/")[2]
                    sess = runtime.get_session(sid)
                    if not sess:
                        self._send_json(404, {"error": "Session not found"})
                    else:
                        self._send_json(200, sess)
                elif path == "/files":
                    self._send_json(200, {"files": runtime.list_files(qs.get("path", [""])[0])})
                elif path == "/files/content":
                    rel = qs.get("path", [""])[0]
                    self._send_json(200, {"path": rel, "content": runtime.read_file(rel)})
                elif path == "/git/status":
                    self._send_json(200, runtime.git_status(qs.get("path", [""])[0]))
                elif path == "/devices":
                    self._send_json(200, {"devices": runtime.list_devices()})
                elif path == "/bluetooth/descriptor":
                    self._send_json(200, runtime.bluetooth_descriptor())
                elif path == "/r/status":
                    self._send_json(200, runtime.r_status())
                elif path == "/office/status":
                    self._send_json(200, runtime.office_status())
                elif path == "/office/template":
                    ext = qs.get("ext", ["docx"])[0]
                    self._send_json(200, runtime.office_template(ext))
                elif path == "/updates/check":
                    self._send_json(200, check_for_updates())
                else:
                    self._send_json(404, {"error": f"Unknown route: {path}"})
            except PermissionError as exc:
                self._send_json(403, {"error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            if path == "/service/stop":
                if runtime.android and self.headers.get("Authorization") != runtime.control:
                    self._send_json(403, {"error": "Use Companion to stop"})
                    return
                if self.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                    self._send_json(403, {"error": "Forbidden: localhost only"})
                    return
                self._send_json(200, {"ok": True})
                if on_stop is not None:
                    threading.Thread(target=on_stop, daemon=True).start()
                return
            if not self._check_auth(path):
                return
            try:
                body = self._read_json()
                if path == "/pair/code":
                    self._send_json(200, runtime.create_pair_code(int(body.get("ttlSec") or 300)))
                elif path == "/pair":
                    res = runtime.pair_device(
                        body.get("code", ""),
                        body.get("deviceName", "NoteComplete Client"),
                        body.get("transport", "lan"),
                    )
                    if not res:
                        self._send_json(400, {"error": "Invalid or expired pairing code"})
                    else:
                        self._send_json(200, res)
                elif path == "/sessions":
                    sess = runtime.create_session(
                        provider=str(body.get("provider") or "shell"),
                        prompt=str(body.get("prompt") or ""),
                        command=body.get("command"),
                        cwd=body.get("cwd"),
                    )
                    self._send_json(201, sess)
                elif path.startswith("/sessions/") and path.endswith("/stop"):
                    sid = path.split("/")[2]
                    sess = runtime.stop_session(sid)
                    if not sess:
                        self._send_json(404, {"error": "Session not found"})
                    else:
                        self._send_json(200, sess)
                elif path == "/code/run":
                    self._send_json(
                        200,
                        runtime.run_code(
                            body.get("language", "python"),
                            body.get("source", ""),
                            int(body.get("timeout") or 20),
                        ),
                    )
                elif path == "/r/eval":
                    self._send_json(
                        200,
                        runtime.r_eval(
                            body.get("code", ""),
                            bool(body.get("figure", False)),
                            int(body.get("width") or 800),
                            int(body.get("height") or 500),
                        ),
                    )
                elif path == "/office/convert":
                    self._send_json(
                        200,
                        runtime.office_convert(
                            body.get("name", "document.docx"),
                            body.get("bytesBase64", ""),
                            body.get("targetExt", "pdf"),
                        ),
                    )
                elif path == "/terminal/exec":
                    self._send_json(200, runtime.run_terminal(str(body.get("command") or "")))
                else:
                    self._send_json(404, {"error": f"Unknown route: {path}"})
            except PermissionError as exc:
                self._send_json(403, {"error": str(exc)})
            except FileNotFoundError as exc:
                self._send_json(404, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            if not self._check_auth(path):
                return
            try:
                body = self._read_json()
                if path == "/files/content":
                    res = runtime.write_file(str(body.get("path") or ""), str(body.get("content") or ""))
                    self._send_json(200, res)
                else:
                    self._send_json(404, {"error": f"Unknown route: {path}"})
            except PermissionError as exc:
                self._send_json(403, {"error": str(exc)})
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})

        def do_DELETE(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            if not self._check_auth(path):
                return
            if path.startswith("/devices/"):
                did = path.split("/")[2]
                if runtime.revoke_device(did):
                    self._send_json(200, {"ok": True, "revoked": did})
                else:
                    self._send_json(404, {"error": "Device not found"})
            elif path.startswith("/sessions/"):
                sid = path.split("/")[2]
                if runtime.delete_session(sid):
                    self._send_json(200, {"ok": True, "deleted": sid})
                else:
                    self._send_json(404, {"error": "Session not found"})
            else:
                self._send_json(404, {"error": f"Unknown route: {path}"})

    return CompanionHTTPHandler


class CompanionServer:
    """Managed HTTP server wrapper usable from both the Foreground Service and KivyMD GUI."""

    def __init__(
        self,
        runtime: CompanionRuntime | None = None,
        on_stop: Callable[[], None] | None = None,
    ) -> None:
        self.runtime = runtime or CompanionRuntime()
        self._on_stop = on_stop
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._httpd is not None

    def _handle_stop_request(self) -> None:
        if self._on_stop is not None:
            try:
                self._on_stop()
            except Exception:
                pass
        self.stop()

    def start(self, blocking: bool = False) -> tuple[str, int]:
        if self.running:
            return self.runtime.bind, self.runtime.port
        ThreadingHTTPServer.allow_reuse_address = True
        self._httpd = ThreadingHTTPServer(
            (self.runtime.bind, self.runtime.port),
            make_handler(self.runtime, on_stop=self._handle_stop_request),
        )
        self.runtime.port = self._httpd.server_address[1]
        if blocking:
            self._httpd.serve_forever(poll_interval=0.5)
        else:
            self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.5}, daemon=True)
            self._thread.start()
        return self.runtime.bind, self.runtime.port

    def stop(self) -> None:
        httpd = self._httpd
        self._httpd = None
        self._thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    bind = os.environ.get("COMPANION_BIND", DEFAULT_BIND)
    port = int(os.environ.get("COMPANION_PORT", str(DEFAULT_PORT)))
    rt = CompanionRuntime(bind=bind, port=port)
    srv = CompanionServer(rt)
    print(f"{APP_NAME} v{APP_VERSION} listening on http://{bind}:{port} (workspace: {rt.workspace})")
    try:
        srv.start(blocking=True)
    except KeyboardInterrupt:
        srv.stop()
