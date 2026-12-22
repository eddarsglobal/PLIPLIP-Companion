# PLIPLIP Companion

Open-source desktop and mobile companion for [PLIPLIP](https://pliplip.com).
The website and server are not included. See [build and security notes](companion/README.md).

Status: five qualified manual beta downloads are available through [PLIPLIP](https://pliplip.com) as of 2026-12-22 (Windows x64, Linux x64, macOS Intel, macOS Apple Silicon and Android APK). See [licenses and corresponding source](https://pliplip.com/companion-releases/licenses/) and [qualification evidence](companion/distribution/evidence/beta-2026-12-22/). Desktop beta requires separate FFmpeg/ffprobe; Windows also requires the official VC++ runtime. Windows is not Authenticode-signed; macOS is not Apple-notarized. Do not disable operating-system safety controls. Report security issues privately to the maintainers via GitHub private vulnerability reporting if available.

An [iOS native personal-development build](companion/ios/README.md) has passed native compilation, installation, Python/TLS and synthetic MP4/M4A tests on an iPhone 13 Pro Max. A user-confirmed YouTube Short test on the physical phone returned source_refused (DownloadError) and left no incomplete file; no retries. Public distribution is separate. There is no public iOS installer.
