import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from distribution.verify_downloads import TARGETS, check_stream, verify_private

class DistributionDownloadsTests(unittest.TestCase):
    def test_hash_and_length(self):
        raw = b"candidate" * 100
        expected = {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        self.assertEqual(check_stream(io.BytesIO(raw), expected), expected)
        for damaged in (raw[:-1], raw + b"x", b"x" + raw[1:]):
            with self.assertRaises(ValueError):
                check_stream(io.BytesIO(damaged), expected)

    def test_private_http_does_not_promote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for target in TARGETS:
                d = root / target
                d.mkdir()
                raw = target.encode()
                q = {"platform": target, "version": "2.1.0", "size": len(raw),
                     "sha256": hashlib.sha256(raw).hexdigest(), "public_release_approved": False}
                name = f"pliplip-{target}-2.1.0" + (".exe" if target.startswith("windows") else ".tar.gz")
                (d / name).write_bytes(raw)
                (d / "qualification.json").write_text(json.dumps(q))
            result = verify_private(root)
            self.assertEqual(set(result), set(TARGETS))
            self.assertTrue(all(not r["public_release_approved"] for r in result.values()))

if __name__ == "__main__":
    unittest.main()
