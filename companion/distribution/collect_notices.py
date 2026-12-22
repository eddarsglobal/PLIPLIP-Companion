"""Collect observed build dependency versions and their installed license files."""
import importlib.metadata as md
import json
from pathlib import Path
import sys
import sysconfig

def collect(folder):
    folder.mkdir(parents=True, exist_ok=True)
    records = []
    notice = ["PLIPLIP Companion — third-party dependency notices", ""]
    for dist in sorted(md.distributions(), key=lambda d: d.metadata.get("Name", "").lower()):
        name, version = dist.metadata.get("Name", ""), dist.version
        if not name:
            continue
        files = []
        for f in dist.files or []:
            if not any(x.lower().startswith(("license", "copying", "notice", "authors")) for x in f.parts[-2:]):
                continue
            path = Path(dist.locate_file(f))
            if not path.is_file() or path.stat().st_size > 1024 * 1024:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            notice.extend([f"=== {name} {version} / {f.name} ===", text, ""])
            files.append(str(f))
        records.append({"name": name, "version": version,
                        "license": dist.metadata.get("License-Expression") or dist.metadata.get("License") or "",
                        "license_files": files})
    python_license = None
    for root in (Path(sys.base_prefix), Path(sysconfig.get_path("stdlib")), Path(sys.base_prefix) / "Resources", Path(sys.base_prefix) / "lib"):
        for filename in ("LICENSE", "LICENSE.txt", "LICENSE.Python.txt"):
            p = root / filename
            if p.is_file():
                python_license = p.read_text(encoding="utf-8", errors="replace")
                break
        if python_license:
            break
    if python_license:
        notice.extend(["=== Python runtime ===", python_license])
    (folder / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(notice), encoding="utf-8")
    (folder / "dependency-inventory.json").write_text(json.dumps({"python": sys.version.split()[0],
        "python_license_found": bool(python_license), "distributions": records,
        "scope": "installed Python build environment; not complete native-library SBOM",
        "distribution_review_complete": False}, indent=2), encoding="utf-8")
    return folder
