# Companion source

PLIPLIP Companion is a local HTTP helper for authorized media downloads. It listens only on 127.0.0.1 with explicit device consent and origin/token validation. It does not collect browser credentials or cookies. YouTube access restrictions remain applicable.

## Desktop
Use Python 3.12+, FFmpeg and ffprobe from trusted system packages.
From the repository root:

    python -m pip install -r companion/distribution/requirements.txt
    python -m unittest discover -s companion -p 'test_*.py'
    python companion/desktop.py

The native build workflow produces candidates, not approved releases. Use external engine mode: no FFmpeg is bundled. Notarization, native signatures, complete third-party distribution review, and installation/update qualification are separate requirements. The production public verification key is intentionally public; private keys are never included.

## Android
The Android directory is a beta using Chaquopy. Build with Android SDK 35 and Gradle 8.14.3. It supports authorized progressive MP4 transfers only in the Android app. The exact release-signed APK was installed, initialized Python, tested consent, and upgraded from versionCode 1 to 2 on an API 35 x86_64 emulator. Physical ARM64 device testing and deeper foreground lifecycle qualification remain outstanding. Debug packages are not production releases.

Third-party dependencies have their own licenses. This repository licenses original Companion source only.

Windows external-engine candidates require Windows 10/11 and the official
Microsoft VC++ Redistributable supplied separately by Microsoft. The packaging
check rejects any embedded Windows API-set/UCRT/VC runtime DLL from this mode.
The Ubuntu source collection records exact source package versions and validates
source members against the SHA-256 entries in their Launchpad .dsc descriptors;
that evidence alone is not final redistribution approval.

## Published manual beta (2026-12-22)

Five assets are published via the separate signed beta catalogue, never the stable automatic updater. All five public HTTPS bodies and notice archives were verified from a Mac. See [verification evidence](distribution/evidence/beta-2026-12-22/) and [licenses/source](https://pliplip.com/companion-releases/licenses/). Desktop updates were rehearsed with an ephemeral key and simulated older metadata; this does not establish historical production upgrade compatibility. No public iOS installer is offered. See [native iOS source and personal build instructions](ios/README.md).

Repeat public verification with `python companion/distribution/verify_beta_downloads.py --output public-downloads.json`.
