#!/usr/bin/env bash
# Run in Termux. Re-running resumes a partial install without removing a distro.
set -euo pipefail
umask 077
if ! command -v pkg >/dev/null; then
  echo "Open this script in Termux, not the Android system shell." >&2
  exit 1
fi
if ! command -v proot-distro >/dev/null; then
  pkg install -y proot-distro
fi
base="$HOME/.notecomplete"
mkdir -p "$base"
if ! proot-distro login notecomplete --isolated -- true >/dev/null 2>&1; then
  proot-distro install debian:trixie --name notecomplete
fi
proot-distro login notecomplete --isolated -- mkdir -p /opt/nc
cat > "$base/debian" <<'RUN'
#!/data/data/com.termux/files/usr/bin/bash
exec proot-distro login notecomplete --isolated --bind "$HOME/.notecomplete:/opt/nc" -- "$@"
RUN
chmod 700 "$base/debian"
"$base/debian" bash -se <<'DEBIAN'
export DEBIAN_FRONTEND=noninteractive
dpkg --configure -a
apt-get -o Acquire::Retries=3 update
apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
  ca-certificates curl git python3 nodejs npm r-base-core fonts-dejavu-core \
  libreoffice-writer libreoffice-calc libreoffice-impress
node -v
npm -v
Rscript --version
soffice --version
DEBIAN
echo "Linux, Git, Python, Node.js, R and Office conversion are installed."
cat > "$base/start" <<'RUN'
#!/data/data/com.termux/files/usr/bin/bash
set -eu
base="$HOME/.notecomplete"
if [ ! -s "$base/runtime.zip" ] || [ ! -s "$base/key" ]; then
  echo "Open Companion > Linux > Set up Linux to link this installation."
  exit 1
fi
echo "Keep this Termux session open. Return to Companion and select an agent."
exec "$base/debian" env -u ANDROID_ARGUMENT PYTHONPATH=/opt/nc/runtime.zip python3 -m backend.linux
RUN
cat > "$base/agent" <<'RUN'
#!/bin/bash
set -eu
case "$1" in
  antigravity)
    if ! command -v agy >/dev/null; then
      echo "Downloading Google Antigravity CLI for Linux…"
      installer=$(mktemp)
      trap 'rm -f "$installer"' EXIT
      curl --retry 3 -fsSL https://antigravity.google/cli/install.sh -o "$installer"
      bash "$installer" --dir /usr/local/bin
      rm -f "$installer"
    fi
    if agy login --status; then exec agy; fi
    exec agy login --no-browser ;;
  claude) package=@anthropic-ai/claude-code; login=(claude auth login) ;;
  codex) package=@openai/codex; login=(codex login --device-auth) ;;
  opencode) package=opencode-ai; login=(opencode auth login) ;;
  gemini) package=@google/gemini-cli; login=(gemini) ;;
  *) exit 2 ;;
esac
if ! command -v "$1" >/dev/null; then
  npm install -g --no-audit --no-fund "$package"
fi
"$1" --version
exec "${login[@]}"
RUN
chmod 700 "$base/start" "$base/agent"
if [ -s "$base/key" ]; then exec "$base/start"; fi
