#!/usr/bin/env bash
# Builds the Linux packages of the relay, with everything bundled (Python,
# Tk for the keys window, GTK + AppIndicator for the tray menu, the icon and
# the browser extension):
#
#   dist/ytdc_<version>_<arch>.deb
#   dist/ytdc-<version>-<arch>.AppImage
#
# Needs: the venv with relay/requirements.txt, PyGObject and pyinstaller
# installed (see README), plus dpkg-deb. Downloads appimagetool on first use.
# The version is APP_VERSION in relay/relay.py.
#
# The packages run on the distro they were built on and newer ones (glibc).
# Build on the oldest distro you want to support.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-$ROOT/venv/bin/python}"
BUILD="$ROOT/build"
DIST="$ROOT/dist"
TOOLS="$ROOT/.build-tools"

VERSION="$("$PY" -c 'import re, sys; print(re.search(r"^APP_VERSION = \"([^\"]+)\"", open(sys.argv[1]).read(), re.M).group(1))' "$ROOT/relay/relay.py")"
DEB_ARCH="$(dpkg --print-architecture)"   # amd64
APPIMAGE_ARCH="$(uname -m)"               # x86_64

echo "==> Building ytdc $VERSION"

# Without these the build still succeeds but silently loses the tray menu or
# the keys window, so stop early instead.
"$PY" - <<'EOF' || { echo "Missing PyGObject, AppIndicator or Tk: see 'Linux extras' in the README." >&2; exit 1; }
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import AyatanaAppIndicator3, Gtk
import tkinter
EOF

rm -rf "$BUILD"
mkdir -p "$BUILD" "$DIST" "$TOOLS"

echo "==> PyInstaller"
"$PY" -m PyInstaller --noconfirm --clean --onedir --windowed --name ytdc \
    --distpath "$BUILD/pyinstaller" --workpath "$BUILD/work" --specpath "$BUILD" \
    --add-data "$ROOT/relay/icon.png:." \
    --add-data "$ROOT/ext:extension" \
    --hidden-import pystray._appindicator \
    --hidden-import pystray._gtk \
    --hidden-import pystray._xorg \
    --hidden-import gi.repository.AyatanaAppIndicator3 \
    --log-level WARN \
    "$ROOT/relay/relay.py"
APP="$BUILD/pyinstaller/ytdc"

"$PY" -c 'import sys; from PIL import Image; Image.open(sys.argv[1]).convert("RGBA").resize((256, 256), Image.LANCZOS).save(sys.argv[2])' \
    "$ROOT/relay/icon.png" "$BUILD/ytdc.png"

# ---------------------------------------------------------------------------
echo "==> .deb"
PKG="$BUILD/deb"
mkdir -p "$PKG/DEBIAN" "$PKG/opt" "$PKG/usr/bin" "$PKG/usr/share/applications" \
         "$PKG/usr/share/icons/hicolor/256x256/apps"
cp -a "$APP" "$PKG/opt/ytdc"
ln -s /opt/ytdc/ytdc "$PKG/usr/bin/ytdc"
cp "$ROOT/packaging/ytdc.desktop" "$PKG/usr/share/applications/ytdc.desktop"
cp "$BUILD/ytdc.png" "$PKG/usr/share/icons/hicolor/256x256/apps/ytdc.png"
chmod -R u=rwX,go=rX "$PKG"

GLIBC="$(ldd --version | head -1 | grep -oE '[0-9]+\.[0-9]+$')"
SIZE="$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: ytdc
Version: $VERSION
Architecture: $DEB_ARCH
Maintainer: ErNaxho <nacho@naxho.xyz>
Depends: libc6 (>= $GLIBC)
Installed-Size: $SIZE
Section: net
Priority: optional
Homepage: https://github.com/ErNaxho/YT-API
Description: Show the YouTube video you're watching in your Discord status
 Tray app that receives the current video from the ytdc browser extension
 and shows it as Discord Rich Presence. Python, the tray libraries and the
 browser extension are bundled; only the Discord desktop app is needed.
EOF
DEB="$DIST/ytdc_${VERSION}_${DEB_ARCH}.deb"
dpkg-deb --root-owner-group --build "$PKG" "$DEB" >/dev/null

# ---------------------------------------------------------------------------
echo "==> AppImage"
AD="$BUILD/AppDir"
mkdir -p "$AD/usr/lib" "$AD/usr/share/applications" "$AD/usr/share/icons/hicolor/256x256/apps"
cp -a "$APP" "$AD/usr/lib/ytdc"
cp "$ROOT/packaging/ytdc.desktop" "$AD/ytdc.desktop"
cp "$ROOT/packaging/ytdc.desktop" "$AD/usr/share/applications/ytdc.desktop"
cp "$BUILD/ytdc.png" "$AD/ytdc.png"
cp "$BUILD/ytdc.png" "$AD/usr/share/icons/hicolor/256x256/apps/ytdc.png"
cp "$BUILD/ytdc.png" "$AD/.DirIcon"
cat > "$AD/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/ytdc/ytdc" "$@"
EOF
chmod +x "$AD/AppRun"

APPIMAGETOOL="$TOOLS/appimagetool-$APPIMAGE_ARCH.AppImage"
if [ ! -x "$APPIMAGETOOL" ]; then
    echo "    downloading appimagetool"
    curl -fsSL -o "$APPIMAGETOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$APPIMAGE_ARCH.AppImage"
    chmod +x "$APPIMAGETOOL"
fi
APPIMAGE="$DIST/ytdc-$VERSION-$APPIMAGE_ARCH.AppImage"
# Extract-and-run: works without FUSE (CI, containers).
ARCH="$APPIMAGE_ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL" --no-appstream "$AD" "$APPIMAGE" >/dev/null

echo "==> Done"
ls -lh "$DEB" "$APPIMAGE"
