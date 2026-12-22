"""Offline contract coverage; no requests to YouTube."""
import importlib, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import pliplip_engine as e

class EngineTests(unittest.TestCase):
    def test_links(self):
        for url in ("https://youtu.be/AbCdEf12345","https://www.youtube.com/shorts/AbCdEf12345?si=abc","https://www.youtube.com/watch?v=AbCdEf12345"):
            self.assertEqual(e.canonical(url),"https://www.youtube.com/watch?v=AbCdEf12345")
        for url in ("http://youtu.be/AbCdEf12345","https://youtube.com.evil.example/watch?v=AbCdEf12345","https://youtube.com@evil.example/watch?v=AbCdEf12345","https://youtu.be:8080/AbCdEf12345","https://youtu.be/short","https://youtube.com/playlist?list=x"):
            with self.assertRaises(ValueError):e.canonical(url)
    def test_format(self):
        self.assertIn("[protocol=https]",e.select_format(0))
        self.assertIn("[acodec!=none]",e.select_format(0))
        self.assertTrue(e.select_format(720).endswith("[height<=720]"))
        with self.assertRaises(ValueError):e.select_format(123)
    def test_source_refusal_and_cleanup(self):
        with tempfile.TemporaryDirectory() as root:
            class Refused:
                def __init__(self,opts):self.opts=opts
                def __enter__(self):return self
                def __exit__(self,*args):return False
                def extract_info(self,*args,**kw):
                    Path(root,"video.mp4.part").write_bytes(b"partial")
                    raise RuntimeError("Sign in to confirm you're not a bot")
            with patch("yt_dlp.YoutubeDL",Refused):
                r=json.loads(e.download(json.dumps(dict(folder=root,height=720,url="https://youtu.be/AbCdEf12345"))))
            self.assertEqual(r["code"],"source_refused")
            self.assertFalse(Path(root,"video.mp4.part").exists())
    def test_real_progress_and_file(self):
        with tempfile.TemporaryDirectory() as root:
            class Success:
                def __init__(self,opts):self.opts=opts
                def __enter__(self):return self
                def __exit__(self,*args):return False
                def extract_info(self,*args,**kw):
                    self.opts["progress_hooks"][0](dict(status="downloading",downloaded_bytes=25,total_bytes=100))
                    self.opts["progress_hooks"][0](dict(status="downloading",downloaded_bytes=100,total_bytes=100))
                    Path(root,"video.mp4").write_bytes(b"fixture")
                    return dict(vcodec="avc1",acodec="mp4a",height=720)
            with patch("yt_dlp.YoutubeDL",Success):
                r=json.loads(e.download(json.dumps(dict(folder=root,height=720,url="https://youtu.be/AbCdEf12345"))))
            self.assertTrue(r["ok"])
            self.assertEqual(json.loads(Path(root,"progress.json").read_text())["percent"],99)
    def test_import_and_tls(self):
        info=json.loads(e.selftest("{}"));self.assertTrue(info["ok"]);self.assertTrue(info["tls_verify"])
if __name__=="__main__":unittest.main()
