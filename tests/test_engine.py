import sys
import unittest
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"custom_components/local_face_recognition"))
from engine import Request, Reply, Face, validate


class Contract(unittest.TestCase):
    def setUp(self):
        self.req = Request(uuid4(),"camera.example",1)
        self.face = Face(uuid4(),uuid4(),0.9,(1,2,20,25))
        self.result = Reply(self.req,640,480,(self.face,))

    def test_series(self):
        other = Request(self.req.series_id,self.req.source,2)
        self.assertEqual(other.series_id,self.req.series_id)
        for key in ("frame_id","request_id"):
            self.assertNotEqual(other.metadata()[key], self.req.metadata()[key])
        self.assertEqual(validate(self.req,self.result),self.result)

    def test_crossed(self):
        for key in ("series_id","frame_id","request_id"):
            with self.assertRaises(ValueError):
                validate(replace(self.req,**{key:uuid4()}),self.result)

    def test_invalid(self):
        for faces in [(self.face,self.face),(replace(self.face,score=float("nan")),),
                      (replace(self.face,bbox=(0,0,641,1)),)]:
            with self.assertRaises(ValueError):
                validate(self.req,replace(self.result,faces=faces))
        with self.assertRaises(ValueError):
            validate(self.req,replace(self.result,diagnostic=True))
