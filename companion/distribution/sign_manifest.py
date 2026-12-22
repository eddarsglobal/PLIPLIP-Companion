"""Offline release signing; explicitly admit only qualified platform artifacts."""
import argparse,base64,json,pathlib,sys,time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import release_update as u
p=argparse.ArgumentParser()
p.add_argument("--key",required=True,type=pathlib.Path);p.add_argument("--output",required=True,type=pathlib.Path)
p.add_argument("artifacts",nargs="+",type=pathlib.Path);a=p.parse_args()
key=serialization.load_pem_private_key(a.key.read_bytes(),password=None)
assert isinstance(key,Ed25519PrivateKey)
assert key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()==u.RELEASE_PUBLIC_KEY
data={"version":u.VERSION,"expires":int(time.time())+30*86400,"artifacts":{}}
for f in a.artifacts:
 q=json.loads((f.parent/"qualification.json").read_text())
 assert q["public_release_approved"] is True and q["version"]==u.VERSION
 assert q["engine_self_test"] and q["installed_listener"] and q["sha256"]==u.digest(f) and q["size"]==f.stat().st_size
 data["artifacts"][q["platform"]]={"name":f.name,"size":f.stat().st_size,"sha256":u.digest(f)}
raw=json.dumps({"payload":data,"signature":base64.b64encode(key.sign(u.canonical(data))).decode()},indent=2).encode()
u.verify_manifest(raw);a.output.write_bytes(raw)
