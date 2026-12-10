#!/usr/bin/env bash
# Upload a built LarpXmem-x86_64.AppImage to Cloudflare R2, update releases.json,
# verify public URLs, and archive a versioned local backup (<version>.AppImage).
#
# Prerequisites:
#   - Authenticated Cloudflare CLI (`cf login` or `CLOUDFLARE_API_TOKEN` in env).
#   - No credentials are stored in this script.
#
# Usage:
#   ./linux/appimage/release-r2.sh <version> [path/to/LarpXmem-x86_64.AppImage]
#
# Environment overrides (all optional):
#   R2_BUCKET       R2 bucket name (default: freaky-larp)
#   R2_PUBLIC_BASE  Public R2 base URL (default: https://pub-e53b1afebf6c46948f7435d80969812f.r2.dev)
#   BACKUP_DIR      Directory for versioned backups (default: ./out/backups)
#   RELEASE_NOTES   Short release summary written into releases.json
#   NOTES_FILE      Path to a file whose contents are used as release notes
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
Usage: ./linux/appimage/release-r2.sh <version> [path/to/LarpXmem-x86_64.AppImage]

Examples:
  ./linux/appimage/release-r2.sh 2.0.1
  ./linux/appimage/release-r2.sh 2.0.1 ./out/LarpXmem-x86_64.AppImage
  RELEASE_NOTES="Perf & stability updates" ./linux/appimage/release-r2.sh 2.0.1 ./LarpXmem-x86_64.AppImage
EOF
  exit 2
}

if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage
fi

VERSION="$1"
if [[ ! "$VERSION" =~ ^[0-9A-Za-z._-]+$ ]]; then
  echo "Invalid version tag: $VERSION" >&2
  exit 2
fi

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APPIMAGE="${2:-$REPO_ROOT/out/LarpXmem-x86_64.AppImage}"
ASSET_NAME="LarpXmem-x86_64.AppImage"
R2_BUCKET="${R2_BUCKET:-freaky-larp}"
R2_PUBLIC_BASE="${R2_PUBLIC_BASE:-https://pub-e53b1afebf6c46948f7435d80969812f.r2.dev}"
R2_PUBLIC_BASE="${R2_PUBLIC_BASE%/}"
BACKUP_DIR="${BACKUP_DIR:-$REPO_ROOT/out/backups}"

for tool in cf sha256sum python3 curl; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "Missing required tool: $tool" >&2
    exit 1
  }
done

if [[ ! -f "$APPIMAGE" ]]; then
  echo "AppImage not found: $APPIMAGE" >&2
  exit 1
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

SHA_FILE="$WORK_DIR/${ASSET_NAME}.sha256"
HASH="$(sha256sum "$APPIMAGE" | awk '{print $1}')"
printf '%s  %s\n' "$HASH" "$ASSET_NAME" > "$SHA_FILE"

KEY_APPIMAGE="releases/${VERSION}/${ASSET_NAME}"
KEY_SHA="releases/${VERSION}/${ASSET_NAME}.sha256"
KEY_MANIFEST="releases/releases.json"

URL_APPIMAGE="${R2_PUBLIC_BASE}/${KEY_APPIMAGE}"
URL_SHA="${R2_PUBLIC_BASE}/${KEY_SHA}"
URL_MANIFEST="${R2_PUBLIC_BASE}/${KEY_MANIFEST}"

echo "==> Uploading ${ASSET_NAME} (${VERSION}) to r2://${R2_BUCKET}/${KEY_APPIMAGE}"
cf r2 objects put "$KEY_APPIMAGE" --bucket-name "$R2_BUCKET" --file "$APPIMAGE"

echo "==> Uploading SHA-256 to r2://${R2_BUCKET}/${KEY_SHA}"
cf r2 objects put "$KEY_SHA" --bucket-name "$R2_BUCKET" --file "$SHA_FILE"

# Fetch existing releases.json if present so previous versions stay listed.
MANIFEST_IN="$WORK_DIR/releases.in.json"
MANIFEST_OUT="$WORK_DIR/releases.json"
if ! curl -fsS "$URL_MANIFEST" -o "$MANIFEST_IN" 2>/dev/null; then
  printf '[]\n' > "$MANIFEST_IN"
fi

NOTES_TEXT="${RELEASE_NOTES:-}"
if [[ -n "${NOTES_FILE:-}" && -f "${NOTES_FILE}" ]]; then
  NOTES_TEXT="$(cat "$NOTES_FILE")"
fi
if [[ -z "$NOTES_TEXT" ]]; then
  NOTES_TEXT="Release ${VERSION}"
fi

python3 - "$MANIFEST_IN" "$MANIFEST_OUT" "$VERSION" "$ASSET_NAME" "$URL_APPIMAGE" "$URL_SHA" "$NOTES_TEXT" <<'PY'
import json
import sys
from pathlib import Path

in_path, out_path, version, asset_name, url_img, url_sha, body = sys.argv[1:]
try:
    data = json.loads(Path(in_path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        data = []
except Exception:
    data = []

entry = {
    "tag_name": version,
    "draft": False,
    "prerelease": False,
    "body": body,
    "assets": [
        {"name": asset_name, "browser_download_url": url_img},
        {"name": f"{asset_name}.sha256", "browser_download_url": url_sha},
    ],
}

data = [item for item in data if not (isinstance(item, dict) and item.get("tag_name") == version)]
data.insert(0, entry)
Path(out_path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY

echo "==> Uploading updated manifest to r2://${R2_BUCKET}/${KEY_MANIFEST}"
cf r2 objects put "$KEY_MANIFEST" --bucket-name "$R2_BUCKET" --file "$MANIFEST_OUT"

echo "==> Verifying public URLs"
curl -fsSI "$URL_APPIMAGE" | grep -iE '^HTTP/|^content-length:' || true
REMOTE_SHA="$(curl -fsS "$URL_SHA" | awk '{print $1}')"
if [[ "$REMOTE_SHA" != "$HASH" ]]; then
  echo "SHA-256 verification mismatch! local=$HASH remote=$REMOTE_SHA" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
BACKUP_APPIMAGE="$BACKUP_DIR/${VERSION}.AppImage"
BACKUP_SHA="$BACKUP_DIR/${VERSION}.AppImage.sha256"
cp -f "$APPIMAGE" "$BACKUP_APPIMAGE"
printf '%s  %s\n' "$HASH" "${VERSION}.AppImage" > "$BACKUP_SHA"
chmod +x "$BACKUP_APPIMAGE"

echo ""
echo "Release ${VERSION} published and verified:"
echo "  AppImage : ${URL_APPIMAGE}"
echo "  SHA-256  : ${URL_SHA}"
echo "  Manifest : ${URL_MANIFEST}"
echo "  Backup   : ${BACKUP_APPIMAGE}"
