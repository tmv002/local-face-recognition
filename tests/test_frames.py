import io
import unittest
from PIL import Image
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from frames import dimensions, rising


class Frames(unittest.TestCase):
    def test_edges(self):
        for old in [None,"on","off","unknown","unavailable"]:
            for new in [None,"on","off","unknown","unavailable"]:
                self.assertEqual(rising(old,new),(old,new)==("off","on"))

    def test_valid(self):
        for fmt in ("JPEG","PNG"):
            f=io.BytesIO()
            Image.new("RGB",(640,480)).save(f,fmt)
            self.assertEqual(dimensions(f.getvalue()),(640,480))
            with self.assertRaises((ValueError,OSError)):
                dimensions(f.getvalue()[:50])

    def test_limits(self):
        for raw in (b"",b"invalid",b"x"*(8*1024*1024+1)):
            with self.assertRaises((ValueError,OSError)):
                dimensions(raw)
