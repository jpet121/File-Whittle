#!/bin/sh
set -eu
sh scripts/build-native.sh
python -m PyInstaller --clean --noconfirm --onedir --add-binary 'libwhittle.so:.' --name 'File Whittle' file_whittle.py
cp docs/Quickstart.txt 'dist/File Whittle/'
tar -czf File-Whittle-Linux-x64.tar.gz -C dist 'File Whittle'
