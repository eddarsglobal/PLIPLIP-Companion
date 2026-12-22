"""Verify actual release downloads; private candidates never become public assets."""
import argparse
import hashlib
import functools
import http.server
import json
from pathlib import Path
import re
import sys
import threading
import urllib.request

TARGETS = ("windows-x64", "linux-x64", "macos-x64", "macos-arm64")
MAX = 256 * 1024 * 1024

def check_stream(response, asset):
    h = hashlib.sha256()
    size = 0
    while chunk := response.read(1024 * 1024):
        size += len(chunk)
        if size > asset["size"] or size > MAX:
            raise ValueError("Oversized download")
        h.update(chunk)
    if size != asset["size"] or h.hexdigest() != asset["sha256"]:
        raise ValueError("Download integrity mismatch")
    return {"size": size, "sha256": h.hexdigest()}

def verify_private(root):
    """Serve candidates temporarily on VPS loopback and download each fully."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass
    results = {}
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(root)))
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        for target in TARGETS:
            folder = root / target
            q = json.loads((folder / "qualification.json").read_text())
            v = q["version"]
            if q["platform"] != target or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v):
                raise ValueError("Invalid qualification")
            name = f"pliplip-{target}-{v}" + (".exe" if target.startswith("windows") else ".tar.gz")
            if not (folder / name).is_file() or not 0 < q["size"] <= MAX:
                raise ValueError("Missing or invalid candidate")
            url = f"http://127.0.0.1:{server.server_port}/{target}/{name}"
            with urllib.request.urlopen(url, timeout=30) as response:
                if response.geturl() != url or response.status != 200:
                    raise ValueError("Unexpected candidate HTTP response")
                results[target] = check_stream(response, q)
                results[target]["public_release_approved"] = q["public_release_approved"]
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)
    return results

def verify_public():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import release_update as updater
    with updater.fetch("manifest.json", 65536) as response:
        payload = updater.verify_manifest(response.read(65537))
    results = {}
    for target in TARGETS:
        asset = payload["artifacts"][target]
        with updater.fetch(asset["name"], asset["size"]) as response:
            if response.status != 200:
                raise ValueError("Unexpected public HTTP status")
            results[target] = check_stream(response, asset)
    return results

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--private-dir", type=Path, help="Local VPS candidate directory; loopback-only HTTP test")
    args = parser.parse_args()
    result = verify_private(args.private_dir.resolve()) if args.private_dir else verify_public()
    print(json.dumps({"scope": "private-loopback" if args.private_dir else "public-https", "downloads": result}, indent=2))
