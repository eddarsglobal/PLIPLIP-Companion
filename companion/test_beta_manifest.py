import tempfile
from pathlib import Path
import unittest
from distribution.sign_beta_manifest import admit
import release_update as u

class BetaGate(unittest.TestCase):
    def test_denies_unqualified_or_altered_artifacts(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"pliplip-windows-x64-2.2.0.exe";p.write_bytes(b"fixture")
            q=dict(platform="windows-x64",version="2.2.0",size=p.stat().st_size,sha256=u.digest(p),
                   beta_release_approved=True,distribution_review_complete=True,native_installation=True,native_update=True,interactive_consent=True,engine_self_test=True,installed_listener=True)
            self.assertEqual(admit(p,q)[0],"windows-x64")
            for flag in ("beta_release_approved","distribution_review_complete","native_installation","native_update","interactive_consent","engine_self_test","installed_listener"):
                with self.assertRaises(ValueError):admit(p,{**q,flag:False})
            p.write_bytes(b"changed")
            with self.assertRaises(ValueError):admit(p,q)
    def test_android_signature_required(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"pliplip-android-0.1.0.apk";p.write_bytes(b"fixture")
            q=dict(platform="android",version="0.1.0",size=p.stat().st_size,sha256=u.digest(p),
                   beta_release_approved=True,distribution_review_complete=True,native_installation=True,native_update=True,interactive_consent=True)
            with self.assertRaises(ValueError):admit(p,q)
            self.assertEqual(admit(p,{**q,"apk_release_signature_verified":True})[0],"android")
