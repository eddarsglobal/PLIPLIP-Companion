import tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import completion_report as r
class ReporterTests(unittest.TestCase):
 def test_durable_retry_and_dedup(self):
  ticket={"receipt":"a"*64,"expires":int(time.time()+600)}
  with tempfile.TemporaryDirectory() as d:
   self.assertTrue(r.record(d,ticket));self.assertTrue(r.record(d,ticket))
   self.assertEqual(len(list(Path(d).glob("*.json"))),1)
   with patch.object(r,"post",return_value=None):r.flush(d)
   self.assertEqual(len(list(Path(d).glob("*.json"))),1)
   with patch.object(r,"post",return_value={"accepted":True,"counted":False}) as send:r.flush(d);send.assert_called_once_with("complete",{"receipt":"a"*64})
   self.assertEqual(len(list(Path(d).glob("*.json"))),0)
 def test_no_ticket_no_report(self):
  with tempfile.TemporaryDirectory() as d:
   self.assertFalse(r.record(d,None))
   self.assertFalse(r.record(d,{"receipt":"x","expires":0}))
   with patch.object(r,"post") as send:r.flush(d);send.assert_not_called()
if __name__=="__main__":unittest.main()
