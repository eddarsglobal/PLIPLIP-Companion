"""Offline-only manual beta catalog; never an automatic-update manifest."""
import argparse
import base64
import json
from pathlib import Path
import sys
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import release_update as u

DESKTOP={"windows-x64","macos-x64","macos-arm64","linux-x64"}

def admit(artifact, q):
    target=q["platform"];version=q["version"]
    if target not in DESKTOP|{"android"}:raise ValueError("Unsupported beta target")
    u.version(version)
    expected=f"pliplip-{target}-{version}"+(".apk" if target=="android" else ".exe" if target.startswith("windows-") else ".tar.gz")
    if artifact.name!=expected or not 0<artifact.stat().st_size<=u.MAX_ASSET:
        raise ValueError("Invalid beta artifact")
    if not all(q.get(k) is True for k in ("beta_release_approved","distribution_review_complete","native_installation","native_update","interactive_consent")):
        raise ValueError("Incomplete beta qualification")
    if target=="android" and q.get("apk_release_signature_verified") is not True:
        raise ValueError("Android release signature required")
    if target in DESKTOP and not all(q.get(k) is True for k in ("engine_self_test","installed_listener")):
        raise ValueError("Desktop engine and listener checks required")
    size=artifact.stat().st_size;digest=u.digest(artifact)
    if q.get("sha256")!=digest or q.get("size")!=size:raise ValueError("Beta artifact changed")
    return target,{"version":version,"name":expected,"size":size,"sha256":digest}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--key",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("artifacts",nargs="+",type=Path)
    a=p.parse_args()
    key=serialization.load_pem_private_key(a.key.read_bytes(),password=None)
    if not isinstance(key,Ed25519PrivateKey) or key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()!=u.RELEASE_PUBLIC_KEY:
        raise ValueError("Wrong signing key")
    data={"channel":"beta","expires":int(time.time())+30*86400,"artifacts":{}}
    for path in a.artifacts:
        q=json.loads((path.parent/"beta-qualification.json").read_text())
        target,asset=admit(path,q)
        if target in data["artifacts"]:raise ValueError("Duplicate target")
        data["artifacts"][target]=asset
    raw=json.dumps({"payload":data,"signature":base64.b64encode(key.sign(u.canonical(data))).decode()},indent=2)
    a.output.write_text(raw,encoding="utf-8")
if __name__=="__main__":main()
