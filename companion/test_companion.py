import importlib.util,json,unittest,urllib.request,urllib.error,threading
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location("companion",Path(__file__).with_name("desktop.py"))
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class CompanionTests(unittest.TestCase):
 def setUp(self):
  c.PAIRED=False;c.CONSENT_PENDING=False;c.ATTEMPTS.clear();c.JOBS.clear();c.ACTIVE=None
  self.server=c.ThreadingHTTPServer(("127.0.0.1",0),c.Handler)
  self.port=self.server.server_port
  self.patch=patch.object(c,"PORT",self.port);self.patch.start()
  self.engine_patch=patch.object(c,"engine_ready",return_value=True);self.engine_patch.start()
  self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.patch.stop();self.engine_patch.stop()
 def post(self,path,data,origin=c.ORIGIN,token=""):
  r=urllib.request.Request(f"http://127.0.0.1:{self.port}"+path,data=json.dumps(data).encode(),headers={"Content-Type":"application/json","Origin":origin,"X-PLIPLIP-Companion":token})
  return json.load(urllib.request.urlopen(r,timeout=3))
 def test_denies_foreign_origin_and_missing_pairing(self):
  for origin in ("https://attacker.example",c.ORIGIN):
   with self.assertRaises(urllib.error.HTTPError) as e:self.post("/status",{"id":"x"},origin)
   self.assertEqual(e.exception.code,403)
 def test_pair_is_single_use_and_token_is_required(self):
  result=self.post("/pair",{"code":c.PAIR})
  self.assertEqual(result["token"],c.TOKEN)
  with self.assertRaises(urllib.error.HTTPError):self.post("/pair",{"code":c.PAIR})
  with self.assertRaises(urllib.error.HTTPError):self.post("/start",{"url":"https://youtu.be/AbCdEf12345"},token="wrong")
 def test_native_consent(self):
  with patch.object(c,"approve_connection",return_value=False) as consent:
   with self.assertRaises(urllib.error.HTTPError) as e:self.post("/connect",{})
   self.assertEqual(e.exception.code,403);self.assertFalse(c.PAIRED)
   with self.assertRaises(urllib.error.HTTPError):self.post("/connect",{},origin="https://attacker.example")
   self.assertEqual(consent.call_count,1)
  with patch.object(c,"approve_connection",return_value=True):
   self.assertEqual(self.post("/connect",{})["token"],c.TOKEN)
   self.assertTrue(c.PAIRED)
 def test_session_never_discloses_token_and_preserves_auth(self):
  self.assertEqual(self.post("/session",{},token="old"),{"connected":False,"media_options":True,"ffmpeg_ready":True})
  self.post("/pair",{"code":c.PAIR})
  self.assertEqual(self.post("/session",{},token=c.TOKEN),{"connected":True,"media_options":True,"ffmpeg_ready":True})
  self.assertEqual(self.post("/session",{},token="old"),{"connected":False,"media_options":True,"ffmpeg_ready":True})
  with self.assertRaises(urllib.error.HTTPError):self.post("/session",{},origin="https://attacker.example",token=c.TOKEN)
 def test_missing_external_engine_is_reported_without_job(self):
  self.post("/pair",{"code":c.PAIR})
  with patch.object(c,"engine_ready",return_value=False):
   self.assertFalse(self.post("/session",{},token=c.TOKEN)["ffmpeg_ready"])
   with self.assertRaises(urllib.error.HTTPError) as e:self.post("/start",{"url":"https://youtu.be/AbCdEf12345"},token=c.TOKEN)
   self.assertEqual(e.exception.code,503);self.assertEqual(c.JOBS,{})
 def test_compatible_sort_keeps_resolution_and_native_mode(self):
  self.assertEqual(c.format_args("720","h264"),["-f","bv+ba/b","-S","res:720,vcodec:h264,acodec:aac"])
  self.assertEqual(c.format_args("original","native"),["-f","bv+ba/b"])
 def test_media_choices(self):
  self.assertEqual(c.format_args("144","native"),["-f","bv+ba/b","-S","res:144"])
  self.assertEqual(c.format_args("144","h264",False),["-f","ba"])
  self.assertEqual(c.media_choices({"include_video":False,"audio_formats":["mp3","flac","mp3"],"audio_quality":"320"})["audio_formats"],["mp3","flac"])
  for invalid in ({"include_video":False},{"audio_formats":["exe"]},{"audio_quality":"999"},{"include_video":"false"},{"quality":"999"}):
   with self.assertRaises(ValueError):c.media_choices(invalid)
 def test_audio_targets(self):
  self.assertEqual(c.audio_target("original","opus","192"),("opus",["-c:a","copy"]))
  self.assertEqual(c.audio_target("mp3","aac","320"),("mp3",["-c:a","libmp3lame","-b:a","320k"]))
  self.assertEqual(c.audio_target("wav","aac","128"),("wav",["-c:a","pcm_s16le"]))
 def test_resolution_metadata_portrait_and_landscape(self):
  self.assertEqual(c.resolutions({"formats":[{"width":720,"height":1280,"vcodec":"avc1"},{"width":256,"height":144,"vcodec":"avc1"},{"width":1920,"height":1080,"vcodec":"none"}]}),[720,144])
 def test_conversion_progress_is_bounded_and_real(self):
  self.assertEqual(c.conversion_progress("out_time_us=45000000",180),25)
  self.assertEqual(c.conversion_progress("out_time_us=180000000",180),99)
  self.assertIsNone(c.conversion_progress("out_time_us=N/A",180))
  self.assertIsNone(c.conversion_progress("out_time_us=45000000",0))
 def test_youtube_allowlist(self):
  for url in ("file:///etc/passwd","https://youtube.com.attacker.example/watch?v=AbCdEf12345","https://youtube.com@127.0.0.1/watch?v=AbCdEf12345","http://youtube.com/watch?v=AbCdEf12345","https://youtube.com:8080/watch?v=AbCdEf12345"):
   with self.assertRaises(ValueError):c.canonical(url)
  self.assertEqual(c.canonical("https://youtu.be/AbCdEf12345"),"https://www.youtube.com/watch?v=AbCdEf12345")
 def test_authenticated_start_and_state(self):
  self.post("/pair",{"code":c.PAIR})
  with patch.object(c,"run"):
   j=self.post("/start",{"url":"https://youtu.be/AbCdEf12345","quality":"720"},token=c.TOKEN)
   self.assertEqual(j["status"],"queued")
   got=self.post("/status",{"id":j["id"]},token=c.TOKEN)
   self.assertNotIn("process",got);self.assertNotIn("url",got)
if __name__=="__main__":unittest.main()
