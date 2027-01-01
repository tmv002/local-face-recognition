import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from gallery import match_people
from engine import Face, Reply, Request
from history import History, allowed, metadata, policy, DAY
from result import build_result


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "archive"
        self.options = dict(history_enabled=True, save_recognized=True, save_unknown=True,
                            threshold=.4, margin=.1, photo_mib=1)
        self.store = History(self.folder, "one", self.options)
        self.id = str(uuid4())
        self.row = dict(correlation_id=self.id, width=320, height=240, status="unknown",
                        unknown_count=1, faces=[dict(box=[40,50,175,200], category="unknown", first=.3)])
        b = BytesIO()
        Image.new("RGB", (320,240), "black").save(b,"JPEG",exif=b"Exif\x00\x00private")
        self.jpeg = b.getvalue()

    def test_opt_in(self):
        off = History(self.folder, "one", {})
        off.write(self.row, self.jpeg)
        self.assertFalse(self.folder.exists())
        self.assertFalse(allowed(policy(self.options), "nofaces", 0))
        self.assertTrue(allowed(policy(self.options), "recognized", 1))
        for key in ("save_unknown","save_recognized","history_enabled"):
            self.assertFalse(allowed(policy({**self.options, key:False}), "recognized", 1))
        self.assertFalse(allowed(policy(self.options), "error", 0))

    def test_full_frame_and_exact_id(self):
        self.store.write(self.row, self.jpeg)
        self.store.write(self.row, self.jpeg)
        self.assertEqual(len(self.store.read()["rows"]), 1)
        self.assertIsNone(self.store.read("other")["jpeg"])
        raw = base64.b64decode(self.store.read(self.id)["jpeg"])
        self.assertNotIn(b"private", raw)
        with Image.open(BytesIO(raw)) as photo:
            self.assertEqual(photo.size, (320,240))
            self.assertGreater(photo.getpixel((41,100))[0], 80)
        self.assertIsNone(History(self.folder,"two",self.options).read(self.id)["jpeg"])

    def test_expiry(self):
        with patch("history.time.time",return_value=1):
            self.store.write(self.row, self.jpeg)
        with patch("history.time.time",return_value=8*DAY):
            self.assertFalse(self.store.read()["rows"][0]["photo"])
        with patch("history.time.time",return_value=91*DAY):
            self.assertEqual(self.store.read()["rows"], [])

    def test_quota(self):
        with patch("history.annotate",return_value=b"x"*600000):
            for uid in ("a","b"):
                self.store.write(dict(self.row,correlation_id=uid),self.jpeg)
        self.assertEqual(self.store.read()["photo_bytes"],600000)
        self.assertIsNone(self.store.read("a")["jpeg"])
        self.assertTrue(self.store.read("b")["jpeg"])

    def test_revocation(self):
        self.store.write(self.row,self.jpeg)
        History(self.folder,"one",dict(self.options, save_unknown=False)).cleanup()
        self.assertIsNone(self.store.read(self.id)["jpeg"])
        History(self.folder,"one",{}).cleanup()
        self.assertFalse(self.store.path.exists())

    def test_privacy(self):
        people = [{"person_id":name, "enabled":True, "references":[{"vector":v}]}
                  for name,v in (("private1",[1,0]),("private2",[0,1]))]
        scores = []
        decision = match_people(people,[1,1],.4,.1,2,ranking=scores)
        self.assertEqual(decision["reason"],"ambiguous")
        request = Request(uuid4(),"camera.test",1)
        face = Face(uuid4(),None,0,(1,2,30,40),tuple(scores),"ambiguous")
        reply = Reply(request,320,240,(face,))
        result = build_result(request,reply,{},count=1,elapsed_ms=15)
        row = metadata(result,reply,self.options,"motion")
        self.assertEqual(row["faces"][0]["gap"],0)
        self.assertNotIn("private",json.dumps(row))
        self.assertNotIn("first",json.dumps(result))
        self.assertIsNone(result["score"])

    def test_bad_photo_preserves_metadata(self):
        self.store.write(self.row,b"bad")
        self.assertEqual(self.store.read()["rows"][0]["photo_error"],"encoding_failed")

    def test_pagination(self):
        for i in range(26):
            self.store.write(dict(self.row,correlation_id=str(i)),None)
        first = self.store.read()["rows"]
        self.assertEqual(len(first),25)
        self.assertEqual(self.store.read(before=first[-1]["seq"])["rows"][0]["correlation_id"],"0")
