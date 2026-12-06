"""GitHub Releases update checker for NoteComplete Companion."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from version import APP_VERSION, GITHUB_REPO


def parse_semver(raw: str) -> tuple[int, int, int, str]:
    """Parse a version tag like 'v0.2.1' or '0.2.1-beta.1' into a sortable tuple."""
    clean = str(raw or "").strip()
    if clean.lower().startswith("v"):
        clean = clean[1:]
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:[-+](.+))?$", clean)
    if not m:
        return (0, 0, 0, clean)
    return (
        int(m.group(1) or 0),
        int(m.group(2) or 0),
        int(m.group(3) or 0),
        m.group(4) or "",
    )


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Return True if `latest` is strictly newer than `current`."""
    l_maj, l_min, l_pat, l_pre = parse_semver(latest)
    c_maj, c_min, c_pat, c_pre = parse_semver(current)
    if (l_maj, l_min, l_pat) != (c_maj, c_min, c_pat):
        return (l_maj, l_min, l_pat) > (c_maj, c_min, c_pat)
    # Stable release beats prerelease of the same version.
    if c_pre and not l_pre:
        return True
    if l_pre and not c_pre:
        return False
    return l_pre > c_pre


def pick_apk_asset(release_json: dict[str, Any]) -> dict[str, Any] | None:
    """Pick the best APK asset from a GitHub Release payload."""
    assets = release_json.get("assets") or []
    apks = [a for a in assets if str(a.get("name", "")).lower().endswith(".apk")]
    if not apks:
        return None
    for a in apks:
        if "arm64" in a.get("name", "").lower() or "release" in a.get("name", "").lower():
            return a
    return apks[0]


def check_for_updates(
    repo: str = GITHUB_REPO,
    current_version: str = APP_VERSION,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Check GitHub Releases for a newer NoteComplete Companion APK."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"NoteComplete-Companion/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {
                "ok": True,
                "update_available": False,
                "current_version": current_version,
                "latest_version": current_version,
                "release_url": f"https://github.com/{repo}/releases",
                "apk_url": "",
                "apk_name": "",
                "notes": "No published releases yet.",
            }
        return {
            "ok": False,
            "error": f"GitHub API HTTP {exc.code}",
            "current_version": current_version,
            "release_url": f"https://github.com/{repo}/releases",
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "current_version": current_version,
            "release_url": f"https://github.com/{repo}/releases",
        }

    tag = str(data.get("tag_name") or "").strip()
    latest = tag.lstrip("vV") or current_version
    apk = pick_apk_asset(data)
    return {
        "ok": True,
        "update_available": is_newer_version(latest, current_version),
        "current_version": current_version,
        "latest_version": latest,
        "tag_name": tag,
        "release_url": str(data.get("html_url") or f"https://github.com/{repo}/releases"),
        "apk_url": str(apk.get("browser_download_url") or "") if apk else "",
        "apk_name": str(apk.get("name") or "") if apk else "",
        "apk_size": int(apk.get("size") or 0) if apk else 0,
        "notes": str(data.get("body") or "").strip(),
    }
