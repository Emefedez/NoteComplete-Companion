#!/usr/bin/env sh
# NoteComplete Companion — Linux Userspace Bootstrap (Termux / PRoot-Alpine / Debian)
set -eu

echo "[NoteComplete Companion] Bootstrapping Linux userspace..."

if command -v pkg >/dev/null 2>&1; then
  echo "[bootstrap] Detected Termux"
  pkg update -y
  pkg install -y git python nodejs-lts proot-distro
elif command -v apk >/dev/null 2>&1; then
  echo "[bootstrap] Detected Alpine (PRoot)"
  apk update
  apk add --no-cache git python3 py3-pip nodejs npm bash curl libreoffice
elif command -v apt-get >/dev/null 2>&1; then
  echo "[bootstrap] Detected Debian/Ubuntu"
  apt-get update
  apt-get install -y git python3 python3-pip nodejs npm curl libreoffice-core libreoffice-writer libreoffice-calc libreoffice-impress
fi

echo "[bootstrap] Optional AI agent CLIs:"
echo "  npm install -g @anthropic-ai/claude-code"
echo "  npm install -g @openai/codex"
echo "  npm install -g opencode-ai"
echo "  npm install -g @google/gemini-cli"
echo "[bootstrap] Done."
