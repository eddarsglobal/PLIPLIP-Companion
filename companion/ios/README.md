# PLIPLIP Companion for iOS — development build

Native SwiftUI application with an embedded CPython interpreter, yt-dlp and AVFoundation. It uses no background server, browser cookies, credentials, proxy rotation, or remote executable downloads. Only an explicit user-confirmed HTTPS YouTube video link is accepted. Access refusals are terminal. Output is stored in this app's sandbox and exported using the native share sheet.

## Build locally (no paid services)

Requirements: Xcode, XcodeGen, Python 3 and an Internet connection to fetch the pinned build dependencies. From this directory:

```sh
bash Scripts/fetch-runtime.sh
xcodegen generate
open PLIPLIP-iOS.xcodeproj
```

Select your connected iPhone in Xcode, add your own Apple Account in Settings → Accounts, and choose your Personal Team in Signing & Capabilities. Use automatic signing with a unique bundle identifier if required. Build and Run. Do not circumvent device trust or signing. Check Apple's free provisioning limits: a personal development profile expires after seven days. This is not a publicly installable IPA or an App Store release.

For an unsigned ARM64 compile-only check:

```sh
xcodebuild -project PLIPLIP-iOS.xcodeproj -scheme PLIPLIP-iOS -configuration Debug -destination 'generic/platform=iOS' -derivedDataPath build CODE_SIGNING_ALLOWED=NO build
PYTHONPATH="$PWD/.runtime/packages" python3 -m unittest discover -s tests -v
```

Only progressive HTTPS MP4 with both audio and video is selected. Resolution choices are maximum bounds, not a guarantee of actual source formats. Audio M4A is produced using AVFoundation; no FFmpeg executable or Deno subprocess is shipped. The 512 MiB input cap, source restrictions, foreground operation and limited progressive formats apply. The test app is French; the PLIPLIP public catalogue supports all ten website languages. This version does not synchronize progress to the website and does not have a public iOS auto-update distribution channel.

The custom URL scheme accepts `pliplip-companion://download?url=<percent-encoded HTTPS YouTube URL>` to prepopulate a link. It never authorizes or starts a download without consent within the app.

## Pinned runtime and licenses

- Python-Apple-support 3.13-b20: https://github.com/beeware/Python-Apple-support (BSD-3-Clause packaging; CPython PSF license and bundled dependency notices).
- CPython 3.13.18: https://docs.python.org/3/license.html
- yt-dlp 2026.12.12: https://github.com/yt-dlp/yt-dlp (Unlicense source; upstream notices).
- certifi 2026.10.23: https://github.com/certifi/python-certifi (MPL-2.0, CA bundle).
- Embedded Python runtime dependencies include OpenSSL, bzip2, libffi, mpdecimal and XZ. Consult the release's bundled notices before binary redistribution. No binary/package runtime is committed by this source-only change; a public iOS release requires completed binary redistribution review and Apple distribution signing.

Hashes are pinned in Scripts/fetch-runtime.sh. Native licensing and release requirements are distinct from the ability to build the private personal app.

## Qualification

The offline unit tests deliberately use mock responses for failure/cleanup and numeric progress. ARM64 compile-only, simulator execution, physical iPhone installation and a real source transfer are separate results; see evidence for tested scope. The Debug-only fixture qualification uses a PLIPLIP-owned synthetic MP4 via HTTPS to verify bytes, tracks and local M4A export; it is not evidence of YouTube access.
