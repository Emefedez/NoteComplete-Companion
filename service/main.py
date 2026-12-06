"""Android Foreground Service entry point for NoteComplete Companion.

Keeps the Companion HTTP/Agent/Euro-Office/Code/R bridge running on :41239
even when the KivyMD control panel GUI is minimized or closed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.server import CompanionRuntime, CompanionServer
from version import APP_NAME, APP_VERSION, DEFAULT_BIND, DEFAULT_PORT


def _start_android_foreground() -> None:
    """Promote the Python-for-Android service to a Foreground Service with notification."""
    try:
        from jnius import autoclass  # type: ignore

        PythonService = autoclass("org.kivy.android.PythonService")
        service = PythonService.mService
        if service is None:
            return
        service.setAutoRestartService(True)
    except Exception:
        # Running outside Android (desktop/test) — no-op.
        pass


def main() -> None:
    _start_android_foreground()
    bind = os.environ.get("COMPANION_BIND", DEFAULT_BIND)
    port = int(os.environ.get("COMPANION_PORT", str(DEFAULT_PORT)))
    runtime = CompanionRuntime(bind=bind, port=port)
    server = CompanionServer(runtime)
    print(f"[{APP_NAME} Service v{APP_VERSION}] Starting on {bind}:{port}", flush=True)
    server.start(blocking=True)


if __name__ == "__main__":
    main()
