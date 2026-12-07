"""GitHub release discovery and SHA-256-verified AppImage replacement for larp-xmem."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

API = "https://api.github.com/repos/DekompileDisDih/larp-xmem/releases/latest"
ASSET = "LarpXmem-x86_64.AppImage"


def fetch(url: str) -> bytes:
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "larp-xmem-launcher"})
    with urlopen(request, timeout=30) as response:
        return response.read()


def latest() -> dict[str, str]:
    release = json.loads(fetch(API))
    assets = {asset["name"]: asset for asset in release.get("assets", [])}
    if ASSET not in assets or ASSET + ".sha256" not in assets:
        raise ValueError("The latest release does not contain an AppImage and checksum.")
    return {
        "version": release["tag_name"],
        "notes": release.get("body") or "No release notes.",
        "url": assets[ASSET]["browser_download_url"],
        "checksum_url": assets[ASSET + ".sha256"]["browser_download_url"],
    }


def is_newer(current: str, remote: str) -> bool:
    if not remote or current in ("", "dev") or current == remote:
        return False
    def parse(tag: str) -> tuple[int, ...] | None:
        parts = tag.lstrip("v").split(".")
        return tuple(int(p) for p in parts) if all(p.isdigit() for p in parts) else None
    cur_v, rem_v = parse(current), parse(remote)
    if cur_v is not None and rem_v is not None:
        return rem_v > cur_v
    return current != remote


def install(release: dict[str, str], target: str | Path) -> None:
    target = Path(target)
    checksum = fetch(release["checksum_url"]).decode("ascii").split()[0].lower()
    if len(checksum) != 64 or any(c not in "0123456789abcdef" for c in checksum):
        raise ValueError("Invalid update checksum")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".larp-xmem-update-", dir=target.parent)
    try:
        digest = hashlib.sha256()
        request = Request(release["url"], headers={"User-Agent": "larp-xmem-launcher"})
        with os.fdopen(fd, "wb") as out, urlopen(request, timeout=60) as response:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if digest.hexdigest() != checksum:
            raise ValueError("Update checksum does not match")
        os.chmod(name, 0o755)
        if target.exists():
            backup_fd, backup_name = tempfile.mkstemp(prefix=target.name + ".previous-", dir=target.parent)
            os.close(backup_fd)
            try:
                shutil.copy2(target, backup_name)
            except OSError:
                os.unlink(backup_name)
                raise
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
