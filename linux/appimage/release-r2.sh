#!/usr/bin/env bash
# End-to-end AppImage builder (Ubuntu 22.04 / glibc 2.35 via Docker) and
# Cloudflare R2 publisher for freaky-larp.
#
# Modes:
#   1. End-to-end build + upload (local release):
#        ./linux/appimage/release-r2.sh <version>
#        ./linux/appimage/release-r2.sh --build-exe <version>
#      Builds the AppImage inside a cached Ubuntu 22.04 Docker image (glibc 2.35),
#      runs GUI regression + --selftest inside Ubuntu 22.04, uploads to R2,
#      updates releases/releases.json (keeping older versions), verifies SHA-256,
#      and saves a versioned backup at ./out/backups/<version>.AppImage.
#
#   2. Upload-only (CI or prebuilt AppImage):
#        ./linux/appimage/release-r2.sh <version> path/to/LarpXmem-x86_64.AppImage
#      Skips Docker and uploads the given AppImage directly.
#
# Prerequisites:
#   - Authenticated Cloudflare CLI (`cf login` or `CLOUDFLARE_API_TOKEN` in env).
#   - Docker daemon running when building locally (omitted when passing an AppImage path).
#   - No credentials or absolute home paths are stored in this script.
#
# Optional environment overrides:
#   R2_BUCKET          R2 bucket name (default: freaky-larp)
#   R2_PUBLIC_BASE     Public R2 base URL (default: https://pub-e53b1afebf6c46948f7435d80969812f.r2.dev)
#   BACKUP_DIR         Directory for versioned backups (default: ./out/backups)
#   BUILDER_IMAGE      Cached Docker builder tag (default: freaky-larp-appimage-builder:22.04)
#   DOCKER_CONTEXT     Docker context name (default: default)
#   RELEASE_NOTES      Short release summary written into releases.json
#   NOTES_FILE         Path to a file whose contents are used as release notes
set -euo pipefail

usage() {
  cat >&2 <<'EOF'
Usage:
  ./linux/appimage/release-r2.sh [--build-exe] [--rebuild-image] <version> [path/to/LarpXmem-x86_64.AppImage]

Examples:
  ./linux/appimage/release-r2.sh 2.0.1
  ./linux/appimage/release-r2.sh --build-exe 2.0.2
  ./linux/appimage/release-r2.sh 2.0.1 ./output/LarpXmem-x86_64.AppImage
EOF
  exit 2
}

BUILD_EXE=0
REBUILD_IMAGE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --build-exe)
      BUILD_EXE=1
      shift
      ;;
    --rebuild-image)
      REBUILD_IMAGE=1
      shift
      ;;
    -h|--help)
      usage
      ;;
    --)
      shift
      break
      ;;
    -*)
      echo "Unknown option: $1" >&2
      usage
      ;;
    *)
      break
      ;;
  esac
done

if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage
fi

VERSION="$1"
if [[ ! "$VERSION" =~ ^[0-9A-Za-z._-]+$ ]]; then
  echo "Invalid version tag: $VERSION" >&2
  exit 2
fi

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ASSET_NAME="LarpXmem-x86_64.AppImage"
R2_BUCKET="${R2_BUCKET:-freaky-larp}"
R2_PUBLIC_BASE="${R2_PUBLIC_BASE:-https://pub-e53b1afebf6c46948f7435d80969812f.r2.dev}"
R2_PUBLIC_BASE="${R2_PUBLIC_BASE%/}"
BACKUP_DIR="${BACKUP_DIR:-$REPO_ROOT/out/backups}"
BUILDER_IMAGE="${BUILDER_IMAGE:-freaky-larp-appimage-builder:22.04}"
DOCKER_CONTEXT="${DOCKER_CONTEXT:-default}"

for tool in cf sha256sum python3 curl; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "Missing required tool: $tool" >&2
    exit 1
  }
done

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

if [[ $# -eq 2 ]]; then
  APPIMAGE="$2"
else
  # End-to-end local build inside Ubuntu 22.04 (glibc 2.35) Docker container.
  command -v docker >/dev/null 2>&1 || {
    echo "Docker is required to build the glibc-2.35 AppImage locally (or pass a prebuilt AppImage path)." >&2
    exit 1
  }

  EXE_PATH="$REPO_ROOT/target/x86_64-pc-windows-msvc/release/larp.exe"
  SHADERS_DIR="$REPO_ROOT/target/shader-replace"
  if [[ "$BUILD_EXE" -eq 1 || ! -f "$EXE_PATH" || ! -d "$SHADERS_DIR" ]]; then
    echo "==> Building larp.exe and replacement shaders (./linux/build.sh)"
    (cd "$REPO_ROOT" && ./linux/build.sh)
  fi

  CACHE_DIR="$REPO_ROOT/.ci-cache"
  OUT_DIR="$REPO_ROOT/out"
  mkdir -p "$CACHE_DIR/pyinstaller" "$OUT_DIR"

  APPIMAGETOOL="$CACHE_DIR/appimagetool"
  if [[ ! -x "$APPIMAGETOOL" ]]; then
    echo "==> Downloading appimagetool into .ci-cache/appimagetool"
    curl -fL --retry 3 -o "$APPIMAGETOOL" \
      https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
    chmod +x "$APPIMAGETOOL"
  fi

  # Use an anonymous Docker config so Docker Desktop credential helpers are never invoked for public ubuntu:22.04.
  DOCKER_CFG="$WORK_DIR/docker-cfg"
  mkdir -p "$DOCKER_CFG"
  printf '{}\n' > "$DOCKER_CFG/config.json"
  export DOCKER_CONFIG="$DOCKER_CFG"

  if [[ "$REBUILD_IMAGE" -eq 1 ]] || ! docker --context "$DOCKER_CONTEXT" image inspect "$BUILDER_IMAGE" >/dev/null 2>&1; then
    echo "==> Building cached Ubuntu 22.04 AppImage builder image ($BUILDER_IMAGE)"
    docker --context "$DOCKER_CONTEXT" build -t "$BUILDER_IMAGE" - <<'DOCKERFILE'
FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y -qq \
      ca-certificates git curl python3-venv libpython3.10 patchelf cabextract librsvg2-bin libfuse2 binutils file \
      libdbus-1-3 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
      libxcb-randr0 libxcb-render-util0 libxcb-xfixes0 libxcb-shape0 libxcb-sync1 \
      libxcb-xkb1 libx11-xcb1 libegl1 libgl1 libfontconfig1 libfreetype6 xvfb xauth \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir pyinstaller PySide6-Essentials Pillow \
    && /opt/venv/bin/pip install --no-cache-dir "umu-launcher[cli] @ git+https://github.com/Open-Wine-Components/umu-launcher.git@cf3d1b107147480c447ffbfb3f789dc74335074c"
ENV PATH="/opt/venv/bin:$PATH"
DOCKERFILE
  fi

  UID_GID="$(id -u):$(id -g)"
  echo "==> Packaging ${ASSET_NAME} (${VERSION}) inside ${BUILDER_IMAGE}"
  docker --context "$DOCKER_CONTEXT" run --rm \
    -v "$REPO_ROOT:/src:ro" \
    -v "$OUT_DIR:/out" \
    -v "$CACHE_DIR:/cache" \
    -e APPIMAGETOOL=/cache/appimagetool \
    -e PYINSTALLER_CONFIG_DIR=/cache/pyinstaller \
    -e OUTPUT_DIR=/out \
    -e LARP_VERSION="$VERSION" \
    -e APPIMAGE_EXTRACT_AND_RUN=1 \
    "$BUILDER_IMAGE" bash -lc "
      set -euo pipefail
      cd /src
      xvfb-run -a env QT_QPA_PLATFORM=xcb python3 linux/launcher/tests/gui_regression.py
      rm -f /out/${ASSET_NAME} /out/${ASSET_NAME}.sha256
      bash linux/appimage/build.sh
      /out/${ASSET_NAME} --selftest
      chown -R ${UID_GID} /out /cache/pyinstaller
    "

  APPIMAGE="$OUT_DIR/$ASSET_NAME"
fi

if [[ ! -f "$APPIMAGE" ]]; then
  echo "AppImage not found: $APPIMAGE" >&2
  exit 1
fi

SHA_FILE="$WORK_DIR/${ASSET_NAME}.sha256"
HASH="$(sha256sum "$APPIMAGE" | awk '{print $1}')"
printf '%s  %s\n' "$HASH" "$ASSET_NAME" > "$SHA_FILE"

KEY_APPIMAGE="releases/${VERSION}/${ASSET_NAME}"
KEY_SHA="releases/${VERSION}/${ASSET_NAME}.sha256"
KEY_MANIFEST="releases/releases.json"

URL_APPIMAGE="${R2_PUBLIC_BASE}/${KEY_APPIMAGE}"
URL_SHA="${R2_PUBLIC_BASE}/${KEY_SHA}"
URL_MANIFEST="${R2_PUBLIC_BASE}/${KEY_MANIFEST}"

# Read and validate the authoritative manifest before changing any objects.
MANIFEST_IN="$WORK_DIR/releases.in.json"
MANIFEST_OUT="$WORK_DIR/releases.json"
if ! cf r2 objects get "$KEY_MANIFEST" --bucket-name "$R2_BUCKET" > "$MANIFEST_IN" 2>/dev/null; then
  if ! curl -fsS "$URL_MANIFEST" -o "$MANIFEST_IN" 2>/dev/null; then
    printf '[]\n' > "$MANIFEST_IN"
  fi
fi
python3 - "$MANIFEST_IN" <<'PYCODE'
import json
import sys
from pathlib import Path
if not isinstance(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), list):
    raise ValueError("Release manifest must be a JSON list")
PYCODE

echo "==> Uploading ${ASSET_NAME} (${VERSION}) to r2://${R2_BUCKET}/${KEY_APPIMAGE}"
cf r2 objects put "$KEY_APPIMAGE" --bucket-name "$R2_BUCKET" --file "$APPIMAGE"

echo "==> Uploading SHA-256 to r2://${R2_BUCKET}/${KEY_SHA}"
cf r2 objects put "$KEY_SHA" --bucket-name "$R2_BUCKET" --file "$SHA_FILE"

REMOTE_SHA="$(curl -fsS "$URL_SHA" | awk '{print $1}')"
if [[ "$REMOTE_SHA" != "$HASH" ]]; then
  echo "SHA-256 verification mismatch! local=$HASH remote=$REMOTE_SHA" >&2
  exit 1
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
data = json.loads(Path(in_path).read_text(encoding="utf-8"))
if not isinstance(data, list):
    raise ValueError("Release manifest must be a JSON list")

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
