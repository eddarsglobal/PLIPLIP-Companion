#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .runtime
cd .runtime
A=Python-3.13-iOS-support.b20.tar.gz
if [ ! -s "$A" ]; then
 curl -fsSL --retry 2 -o "$A.part" "https://github.com/beeware/Python-Apple-support/releases/download/3.13-b20/$A"
 mv "$A.part" "$A"
fi
printf '%s  %s\n' 817b564fc4cc89be39ae1b165c8e1840efcbbfa3dfdd4e66dc2937319ce229a5 "$A" | shasum -a 256 -c
test -f Python.xcframework/Info.plist || tar -xzf "$A"
PYTHON=${PYTHON:-python3}
"$PYTHON" -m pip download --only-binary=:all: --no-deps --dest . 'yt-dlp==2026.12.12' 'certifi==2026.10.23'
printf '%s  %s\n' 76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974 yt_dlp-2026.12.12-py3-none-any.whl | shasum -a 256 -c
printf '%s  %s\n' e9b54de76e530bb6cf0ccd036787103acb58fd42ba930ea8bf948ddbaa2f61d1 certifi-2026.10.23-py3-none-any.whl | shasum -a 256 -c
mkdir -p packages
"$PYTHON" -m pip install --upgrade --no-deps --no-index --find-links . --target packages 'yt-dlp==2026.12.12' 'certifi==2026.10.23'
