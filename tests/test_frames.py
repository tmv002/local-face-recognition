import io
import unittest
from PIL import Image
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from frames import crop_roi, dimensions, load_image, rising, roi_pixels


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

    def test_roi_projection_and_crop(self):
        self.assertEqual(roi_pixels({"left": 0, "top": 0, "right": 100, "bottom": 100},
                                    640, 480), (0, 0, 640, 480))
        self.assertEqual(roi_pixels({"left": 10, "top": 20, "right": 90, "bottom": 80},
                                    1400, 1900), (140, 380, 1260, 1520))
        image = Image.new("RGB", (640, 480), "#123456")
        crop, box = crop_roi(image, {"left": 25, "top": 25, "right": 75, "bottom": 75})
        self.assertEqual(box, (160, 120, 480, 360))
        self.assertEqual(crop.size, (320, 240))
        with self.assertRaises(ValueError):
            roi_pixels({"left": 50, "top": 0, "right": 40, "bottom": 100}, 640, 480)
        with self.assertRaises(ValueError):
            roi_pixels({"left": 0, "top": 0, "right": 100}, 640, 480)
        stream = io.BytesIO()
        Image.new("RGB", (320, 240), "red").save(stream, "PNG")
        self.assertEqual(load_image(stream.getvalue()).size, (320, 240))
