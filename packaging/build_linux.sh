#!/usr/bin/env bash
# Builds the Linux packages of the relay. Bundled: Python, Tk for the keys
# window, PyGObject, the icon and the browser extension. NOT bundled: the
# desktop's own libraries (GTK, AppIndicator, GLib, fontconfig, X11...).
# Every desktop has them, and mixing bundled copies with the system's newer
# ones breaks the tray (the GTK of the system ends up loaded on top of old
# bundled GLib/fontconfig). The .deb lists them as dependencies instead.
#
#   dist/ytdc_<version>_<arch>.deb
#   dist/ytdc-<version>-<arch>.AppImage
#
# Needs: the venv with relay/requirements.txt, PyGObject and pyinstaller
# installed (see README), plus dpkg-deb. Downloads appimagetool on first use;
# SKIP_APPIMAGE=1 builds only the .deb.
# The version is APP_VERSION in relay/relay.py.
#
# The packages run on the distro they were built on and newer ones (glibc).
# Build on the oldest distro you want to support.
set -Eeuo pipefail

# On failure, name the command and line. On GitHub this becomes an
# annotation, which (unlike the full log) is visible without logging in.
trap 'rc=$?; msg="build_linux.sh line $LINENO: \"$BASH_COMMAND\" failed (exit $rc)"
      if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::error title=Linux build failed::$msg"; else echo "ERROR: $msg" >&2; fi' ERR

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

# Keep PyInstaller's hands off the desktop libraries reached through
# PyGObject: its GTK/GLib hooks would bundle ~200 MB of GTK, themes and icons
# and point the system's GTK at those copies at startup. Left out of the
# build, PyGObject loads them from the system at runtime (via its own
# importer and the system's typelibs).
GI_SYSTEM_MODULES=""
for m in GLib GObject Gio GModule GLibUnix GioUnix GIRepository Gtk Gdk GdkPixbuf \
         Pango PangoCairo cairo Atk HarfBuzz freetype2 xlib DBus \
         AyatanaAppIndicator3 AppIndicator3; do
    GI_SYSTEM_MODULES="$GI_SYSTEM_MODULES --exclude-module gi.repository.$m"
done

echo "==> PyInstaller"
"$PY" -m PyInstaller --noconfirm --clean --onedir --windowed --name ytdc \
    --distpath "$BUILD/pyinstaller" --workpath "$BUILD/work" --specpath "$BUILD" \
    --add-data "$ROOT/relay/icon.png:." \
    --add-data "$ROOT/ext:extension" \
    --hidden-import pystray._appindicator \
    --hidden-import pystray._gtk \
    --hidden-import pystray._xorg \
    --collect-submodules gi \
    $GI_SYSTEM_MODULES \
    --log-level WARN \
    "$ROOT/relay/relay.py"
APP="$BUILD/pyinstaller/ytdc"

# PyGObject loads its per-library fixes (gi.overrides.GObject, ...Gtk) by
# name at runtime; without them pystray fails on GObject.idle_add.
# (Listing to a file first: "| grep -q" can cut the listing off mid-write,
# which pipefail counts as a failure.)
"$PY" -m PyInstaller.utils.cliutils.archive_viewer -l -r "$APP/ytdc" > "$BUILD/archive.txt"
if ! grep -q "'gi.overrides.GObject'" "$BUILD/archive.txt"; then
    echo "PyGObject overrides missing from the build. gi modules found:" >&2
    grep -o "'gi[.a-zA-Z_]*'" "$BUILD/archive.txt" | tr '\n' ' ' >&2
    false
fi

# Drop bundled copies of libraries the desktop provides (see top of file).
# Names with a hash (libfreetype-57f805ba.so) are Pillow's private copies and
# stay.
SYSTEM_LIBS='libglib-2\.0|libgobject-2\.0|libgio-2\.0|libgmodule-2\.0|libgthread-2\.0|libgirepository-[12]\.0|libffi|libpcre2-8|libblkid|libmount|libselinux|libfontconfig|libfreetype|libharfbuzz|libexpat|libX11|libX11-xcb|libXau|libXdmcp|libXext|libXft|libXrender|libXss|libxcb|libz|libpng16|liblzma|libstdc\+\+|libgcc_s|libuuid|libbsd|libmd|libdbus-1|libgtk-3|libgdk-3|libgdk_pixbuf-2\.0|libpango[a-z0-9]*-1\.0|libcairo[a-z-]*|libatk[a-z-]*-1\.0|libepoxy|libwayland-[a-z]+|libayatana-[a-z0-9-]+|libdbusmenu-[a-z0-9-]+'
find "$APP/_internal" -maxdepth 1 -type f -regextype posix-extended \
    -regex ".*/($SYSTEM_LIBS)\.so(\..*)?" -print -delete | sed 's|.*/|    dropped |'
# Their typelibs too: gi then uses the system's, which match its libraries.
rm -rf "$APP/_internal/gi_typelibs"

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

GLIBC="$(getconf GNU_LIBC_VERSION | awk '{print $2}')"
SIZE="$(du -sk --exclude=DEBIAN "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: ytdc
Version: $VERSION
Architecture: $DEB_ARCH
Maintainer: ErNaxho <nacho@naxho.xyz>
Depends: libc6 (>= $GLIBC), libgtk-3-0t64 | libgtk-3-0, gir1.2-gtk-3.0,
 libayatana-appindicator3-1, gir1.2-ayatanaappindicator3-0.1,
 libgirepository-2.0-0, libglib2.0-0t64 | libglib2.0-0, libfontconfig1,
 libfreetype6, libx11-6, libxft2, libxss1, libffi8, libstdc++6, zlib1g
Installed-Size: $SIZE
Section: net
Priority: optional
Homepage: https://github.com/ErNaxho/YT-API
Description: Show the YouTube video you're watching in your Discord status
 Tray app that receives the current video from the ytdc browser extension
 and shows it as Discord Rich Presence. Python and the browser extension
 are bundled; the desktop libraries come from the system.
EOF
DEB="$DIST/ytdc_${VERSION}_${DEB_ARCH}.deb"
dpkg-deb --root-owner-group --build "$PKG" "$DEB" >/dev/null

if [ -n "${SKIP_APPIMAGE:-}" ]; then
    echo "==> Done (AppImage skipped)"
    ls -lh "$DEB"
    exit 0
fi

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
