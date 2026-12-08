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
  --exclude-module PySide6.QtQml \
  --exclude-module PySide6.QtQuick \
  --exclude-module PySide6.QtQuickWidgets \
  --exclude-module PySide6.QtNetwork \
  --exclude-module PySide6.QtSql \
  --exclude-module PySide6.QtMultimedia \
  --exclude-module PySide6.QtMultimediaWidgets \
  --exclude-module PySide6.QtWebEngineCore \
  --exclude-module PySide6.QtWebEngineWidgets \
  --exclude-module PySide6.QtOpenGL \
  --exclude-module PySide6.QtOpenGLWidgets \
  --exclude-module PySide6.QtPrintSupport \
  --exclude-module PySide6.QtSvg \
  --exclude-module PySide6.QtTest \
  --exclude-module PySide6.QtDBus \
  --exclude-module PySide6.QtXml \
  --exclude-module PySide6.QtConcurrent \
  --exclude-module PySide6.QtPdf \
  --exclude-module PySide6.QtCharts \
  --exclude-module PySide6.Qt3DCore \
  --add-data "$repo/linux/launcher/larp-xmem.svg:." \
  "$repo/linux/launcher/larp_launcher.py"

# Prune unused Qt6 runtime extras (translations, QML, unused plugins) to keep the AppImage lean.
pyside_dir="$work/dist/larp-xmem/_internal/PySide6"
if [[ -d "$pyside_dir" ]]; then
  rm -rf "$pyside_dir/Qt/translations" "$pyside_dir/Qt/qml" "$pyside_dir/Qt/resources"
  rm -rf "$pyside_dir/Qt/plugins/sqldrivers" "$pyside_dir/Qt/plugins/multimedia" \
         "$pyside_dir/Qt/plugins/printsupport" "$pyside_dir/Qt/plugins/position" \
         "$pyside_dir/Qt/plugins/geoservices" "$pyside_dir/Qt/plugins/tls" \
         "$pyside_dir/Qt/plugins/networkinformation" "$pyside_dir/Qt/plugins/qmllint"
fi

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
case "${1:-}" in
  --play|--run)
    shift
    exec "$root/usr/linux/run.sh" "$@"
    ;;
  --setup)
    shift
    exec "$root/usr/linux/setup.sh" "$@"
    ;;
esac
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
