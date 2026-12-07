#!/usr/bin/env bash
# Assemble LarpXmem-x86_64.AppImage from a prebuilt release binary + replacement shaders.
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
: "${APPIMAGETOOL:?Set APPIMAGETOOL to an executable appimagetool}"

exe="$repo/target/x86_64-pc-windows-msvc/release/larp.exe"
shaders="$repo/target/shader-replace"
test -f "$exe" || { echo "Missing $exe — run ./linux/build.sh first" >&2; exit 1; }
test -d "$shaders" || { echo "Missing $shaders — run ./linux/build.sh first" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

python3 -m PyInstaller \
  --noconfirm --clean --onedir --name larp-xmem \
  --paths "$repo/linux/launcher" \
  --distpath "$work/dist" --workpath "$work/build" --specpath "$work" \
  --collect-all PySide6 \
  --add-data "$repo/linux/launcher/larp-xmem.svg:." \
  "$repo/linux/launcher/larp_launcher.py"

app="$work/AppDir"
mkdir -p "$app/usr/bin" "$app/usr/linux" "$app/usr/target/x86_64-pc-windows-msvc/release" "$app/usr/target/shader-replace"

cp -a "$work/dist/larp-xmem" "$app/usr/bin/"
cp "$repo/linux/run.sh" "$repo/linux/setup.sh" "$repo/linux/common.sh" "$app/usr/linux/"
chmod +x "$app/usr/linux/run.sh" "$app/usr/linux/setup.sh"
cp "$exe" "$app/usr/target/x86_64-pc-windows-msvc/release/larp.exe"
cp -a "$shaders/." "$app/usr/target/shader-replace/"

cat > "$app/AppRun" <<'RUN'
#!/usr/bin/env bash
set -eu
root="$(cd "$(dirname "$0")" && pwd)"
export LARP_LAUNCH_ROOT="$root/usr"
export LARP_VERSION="@VERSION@"
exec "$root/usr/bin/larp-xmem/larp-xmem" "$@"
RUN

python3 - "$app/AppRun" <<'PYVERSION'
import os, pathlib, shlex, sys
path = pathlib.Path(sys.argv[1])
path.write_text(path.read_text().replace('"@VERSION@"', shlex.quote(os.environ.get('LARP_VERSION', 'dev'))))
PYVERSION
chmod +x "$app/AppRun"

cat > "$app/larp-xmem.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=larp-xmem
Comment=Launch and configure larp-xmem
Exec=larp-xmem
Icon=larp-xmem
Categories=Game;
Terminal=false
DESKTOP

cp "$repo/linux/launcher/larp-xmem.svg" "$app/larp-xmem.svg"

out="${OUTPUT_DIR:-$PWD}"
mkdir -p "$out"
ARCH=x86_64 "$APPIMAGETOOL" "$app" "$out/LarpXmem-x86_64.AppImage"
(cd "$out" && sha256sum LarpXmem-x86_64.AppImage > LarpXmem-x86_64.AppImage.sha256)
