import base64,json,sys,tempfile,time,unittest,hashlib
from unittest.mock import patch
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature
sys.path.insert(0,str(Path(__file__).resolve().parent))
import release_update as u
class ReleaseTests(unittest.TestCase):
 def setUp(self):
  self.key=Ed25519PrivateKey.generate()
  self.pub=self.key.public_key().public_bytes(serialization.Encoding.Raw,serialization.PublicFormat.Raw).hex()
  self.now=2000000000
  self.body={"version":"2.2.0","expires":self.now+100,"artifacts":{"windows-x64":{"name":"pliplip-windows-x64-2.2.0.exe","size":3,"sha256":"a"*64}}}
 def sign(self,body=None):
  body=body or self.body
  return json.dumps({"payload":body,"signature":base64.b64encode(self.key.sign(u.canonical(body))).decode()}).encode()
 def test_valid(self):
  self.assertEqual(u.verify_manifest(self.sign(),self.pub,self.now),self.body)
 def test_tampering(self):
  tampered=json.loads(self.sign());tampered["payload"]["version"]="9.0.0"
  with self.assertRaises(InvalidSignature):u.verify_manifest(json.dumps(tampered).encode(),self.pub,self.now)
 def test_expiry(self):
  with self.assertRaises(ValueError):u.verify_manifest(self.sign(),self.pub,self.now+101)
 def test_wrong_asset(self):
  self.body["artifacts"]["windows-x64"]["name"]="../evil.exe"
  with self.assertRaises(ValueError):u.verify_manifest(self.sign(),self.pub,self.now)
 def test_corrupt_file(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"file";p.write_bytes(b"abc")
   with self.assertRaises(ValueError):u.validate_file(p,self.body["artifacts"]["windows-x64"])
 def test_managed_update_rejects_unmanaged_path(self):
  with tempfile.TemporaryDirectory() as d:
   with patch.object(u,"update_root",return_value=Path(d)/"other"):
    with self.assertRaises(ValueError):u.apply_release(d)
 def test_version_order(self):
  self.assertGreater(u.version("2.10.0"),u.version("2.9.9"))
if __name__=="__main__":unittest.main()
