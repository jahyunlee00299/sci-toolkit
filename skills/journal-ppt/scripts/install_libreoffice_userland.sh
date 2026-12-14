#!/bin/sh
# install_libreoffice_userland.sh -- LibreOffice without sudo: download the official deb bundle and unpack it with dpkg -x.
# conda-forge has no linux libreoffice package , so this is the userland route.
# Result: $DEST/lo_x/opt/libreoffice*/program/soffice  (render_preview.py finds it under ~/.cache/journal-ppt/lo/lo_x).
# Downloads go into their own new directory (untrusted data); the stable version is read from the official index.
set -eu
DEST="${1:-$HOME/.cache/journal-ppt/lo}"
mkdir -p "$DEST/lo_dl" "$DEST/lo_x"
VER=$(curl -sL -m 30 https://download.documentfoundation.org/libreoffice/stable/ | grep -o 'href="[0-9.]*/"' | tr -d 'href="/' | sort -V | tail -1)
[ -n "$VER" ] || { echo "cannot read stable version" >&2; exit 1; }
cd "$DEST/lo_dl"
curl -sL -m 1200 -o lo.tar.gz "https://download.documentfoundation.org/libreoffice/stable/$VER/deb/x86_64/LibreOffice_${VER}_Linux_x86-64_deb.tar.gz"
tar -xzf lo.tar.gz
for f in */DEBS/*.deb; do dpkg -x "$f" "$DEST/lo_x"; done
ls "$DEST"/lo_x/opt/libreoffice*/program/soffice
