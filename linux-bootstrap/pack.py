"""Bundle the same backend sources for Debian's Python (not Android bytecode)."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
with ZipFile(root / "linux-bootstrap/runtime.zip", "w", ZIP_DEFLATED) as out:
    for name in ("backend/__init__.py", "backend/server.py", "backend/linux.py", "updater.py", "version.py"):
        out.write(root / name, name)
