"""Private native update rehearsal with an ephemeral test signing key.

Run only in an isolated, network-disabled disposable environment; does not
publish, sign production manifests, or modify the user's actual installation.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_update as updater

def main(archive, previous=None):
    if sys.platform != "linux" or os.environ.get("PLIPLIP_ISOLATED_REHEARSAL") != "1":
        raise RuntimeError("Run only inside the isolated Linux rehearsal")
    home = Path.home()
    if not home.name.startswith("pliplip-update-test-") or not home.is_dir():
        raise RuntimeError("Disposable home required")
    target = updater.install_target()
    target.parent.mkdir(parents=True, exist_ok=True)
    old_engine_ok=None
    if previous:
        old_stage=home/"old-extract";old_stage.mkdir()
        old_app=updater.extract(old_stage,previous)
        shutil.copy2(old_app,target)
        old_report=home/"old-engine.json"
        old_check=subprocess.run([str(target),"--self-test-report",str(old_report)],timeout=60)
        old_details=json.loads(old_report.read_text()) if old_report.exists() else {}
        old_engine_ok=old_check.returncode==0 and old_details.get("ok") is True
        print("PREVIOUS_ENGINE",json.dumps(old_details),flush=True)
    else:
        target.write_bytes(b"PLIPLIP PREVIOUS INSTALLATION TEST FIXTURE")
    old_hash = updater.digest(target)
    root = updater.update_root()
    stage = root / "release-test"; stage.mkdir()
    dest = stage / archive.name
    shutil.copyfile(archive, dest)
    key = Ed25519PrivateKey.generate()
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    payload = {"version": updater.VERSION, "expires": int(time.time()) + 3600,
               "artifacts": {updater.platform_id(): {"name": dest.name, "size": dest.stat().st_size,
                                                       "sha256": updater.digest(dest)}}}
    envelope = {"payload": payload, "signature": base64.b64encode(key.sign(updater.canonical(payload))).decode()}
    (stage / "manifest.json").write_text(json.dumps(envelope))
    # Exercise genuine Ed25519/size/hash/archive/atomic replacement paths, with
    # a distinct ephemeral trust root; the production key never participates.
    verify = updater.verify_manifest
    updater.verify_manifest = lambda raw: verify(raw, key=pub)
    if not updater.apply_release(stage):
        raise RuntimeError("Update application did not succeed")
    backup = target.with_name(target.name + ".previous-" + stage.name)
    assert updater.digest(backup) == old_hash
    # Native frozen executable actually starts; no real source transfer.
    request = urllib.request.Request("http://127.0.0.1:18767/session", data=b"{}",
                                    headers={"Origin": "https://pliplip.com", "Content-Type": "application/json"})
    for _ in range(60):
        try:
            with urllib.request.urlopen(request, timeout=1) as response:
                state = json.load(response)
            if state.get("media_options") is True and state.get("connected") is False:
                break
        except OSError:
            time.sleep(1)
    else:
        raise RuntimeError("Updated native executable did not start")
    print(json.dumps({"scope": "isolated linux native update rehearsal", "previous_engine_ok":old_engine_ok,"new_ffmpeg_ready":state.get("ffmpeg_ready"), "ephemeral_test_key": True,
                      "prior_installation": previous.name if previous else "synthetic fixture", "signed_manifest": True,
                      "replacement": True, "rollback_copy": True, "new_listener": True}))
if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None)
