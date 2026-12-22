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
The Android directory is a prototype using Chaquopy. Build with Android SDK 35 and Gradle 8.14.3. It supports authorized progressive MP4 transfers only; native device qualification, stable signing and foreground lifecycle work remain outstanding. Debug packages are not production releases.

Third-party dependencies have their own licenses. This repository licenses original Companion source only.

Windows external-engine candidates require Windows 10/11 and the official
Microsoft VC++ Redistributable supplied separately by Microsoft. The packaging
check rejects any embedded Windows API-set/UCRT/VC runtime DLL from this mode.
The Ubuntu source collection records exact source package versions and validates
source members against the SHA-256 entries in their Launchpad .dsc descriptors;
that evidence alone is not final redistribution approval.
