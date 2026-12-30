from io import BytesIO
import math
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4
import numpy as np
from PIL import Image
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from engine import Request
from gallery import GalleryStore
from native import (NativeEngine, NativeWorker, WorkerError, extract_reference,
                    header_for, unpack)
from runtime import RuntimeInfo

ENGINE = {
    "engine_id": "retail0095", "model_version": "intel-retail-0095-fp16",
    "model_sha256": "1" * 64, "preprocessing": "retail0095-align128-bgr-v1",
    "input_side": 128, "vector_dim": 256,
    "metric": "cosine_similarity", "normalization": "l2",
}
EMBEDDING = np.zeros(256, dtype=np.float32)
EMBEDDING[0] = 1.0


def jpeg(width=800, height=512):
    stream = BytesIO()
    Image.new("RGB", (width, height), (100, 110, 120)).save(stream, "JPEG")
    return stream.getvalue()


def detection_payload(width, height, faces=1):
    chunks = []
    for stride in (8, 16, 32):
        n = (height // stride) * (width // stride)
        cls = np.zeros((n, 1), dtype=np.float32)
        obj = np.zeros((n, 1), dtype=np.float32)
        box = np.zeros((n, 4), dtype=np.float32)
        pts = np.zeros((n, 10), dtype=np.float32)
        if stride == 8:
            cells = [2 * (width // 8) + 2] if faces else []
            if faces > 1:
                cells.append(3 * (width // 8) + 3)
            for index in cells:
                cls[index, 0] = 1.0
                obj[index, 0] = 1.0
                pts[index] = [0, 0, 2, 0, 1, 1, -1, 2, 1, 2]
        chunks.extend((cls, obj, box, pts))
    return np.concatenate([chunk.ravel() for chunk in chunks])


class FakeWorker:
    def __init__(self, *, fail=False, faces=1):
        self.alive = False
        self.started = False
        self.closed = False
        self.killed = False
        self.fail = fail
        self.faces = faces
        self.requests = []

    def start(self):
        if not self.alive:
            self.started = True
            self.alive = True

    def request(self, op, image, series_id, request_id, frame_id, *, timeout=15):
        if self.fail:
            self.fail = False
            raise WorkerError("timeout")
        self.requests.append((op, image.size, str(series_id), str(request_id), str(frame_id)))
        if op == 2:
            return detection_payload(image.width, image.height, self.faces)
        return EMBEDDING.copy()

    def close(self):
        self.closed = True
        self.alive = False

    def kill(self):
        self.killed = True
        self.alive = False


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.info = RuntimeInfo(root=self.root, runtime_dir=self.root / "runtime",
                                abi="linux-x86_64-musl", manifest_sha256="0" * 64, engine=ENGINE)
        self.gallery = GalleryStore(self.root / ".storage" / "gallery.json")
        person = self.gallery.create_person("Synthetic", "known", ENGINE)
        self.person_id = person["person_id"]
        self.gallery.add_reference(self.person_id, EMBEDDING.tolist(), ENGINE)
        self.document = self.gallery.snapshot()
        self.request = Request(uuid4(), "camera.fixture", 1)

    def engine(self, mode, workers):
        def factory():
            worker = workers.pop(0)
            return worker
        return NativeEngine(self.root, self.info, mode=mode, detector_side="640",
                            threshold=0.3, margin=0.0, worker_factory=factory)

    def test_engine_mismatch_before_worker_start(self):
        from gallery import GalleryError
        self.document["engine"]["model_sha256"] = "a" * 64
        engine = self.engine("performance", [])
        with self.assertRaises(GalleryError) as error:
            engine.process(self.request, jpeg(), self.document)
        self.assertEqual(error.exception.code, "engine_mismatch")
        self.assertEqual(engine.starts, 0)

    def test_dead_worker_is_reaped(self):
        old, replacement = FakeWorker(), FakeWorker()
        engine = self.engine("performance", [old, replacement])
        engine.process(self.request, jpeg(), self.document)
        old.close()
        engine.process(self.request, jpeg(), self.document)
        self.assertTrue(old.killed)
        engine.close()

    def test_shared_deadline(self):
        worker = FakeWorker()
        engine = self.engine("performance", [worker])
        with patch("native.time.monotonic", side_effect=[0, 1, 16]):
            with self.assertRaises(WorkerError) as caught:
                engine.process(self.request, jpeg(), self.document)
        self.assertEqual(caught.exception.code, "timeout")
        self.assertTrue(worker.killed)

    def test_protocol_header_layout(self):
        request = Request(uuid4(), "camera.fixture", 1)
        header = header_for(2, 416, 640, request.series_id, request.request_id, request.frame_id)
        self.assertEqual(len(header), 64)
        self.assertEqual(header[:4], b"LFR2")
        self.assertEqual(header[4:20], request.series_id.bytes)
        self.assertEqual(header[20:36], request.request_id.bytes)
        self.assertEqual(header[36:52], request.frame_id.bytes)

    def test_economy_and_performance_lifecycle(self):
        first_worker = FakeWorker()
        workers = [first_worker]
        engine = self.engine("economy", workers)
        reply = engine.process(self.request, jpeg(), self.document)
        self.assertEqual(len(reply.faces), 1)
        self.assertEqual(str(reply.faces[0].person_id), self.person_id)
        self.assertAlmostEqual(reply.faces[0].score, 1.0, places=5)
        self.assertTrue(first_worker.closed or first_worker.killed)
        self.assertIsNone(engine.worker)
        second_worker = FakeWorker()
        workers.append(second_worker)
        engine.process(self.request, jpeg(), self.document)
        self.assertEqual(second_worker.started, True)
        self.assertEqual(engine.starts, 2)
        # Both detect and embed operations share series/request/frame correlation IDs.
        first = first_worker.requests
        self.assertEqual([item[0] for item in first], [2, 1])
        self.assertEqual(first[0][2:], first[1][2:])

        persistent = FakeWorker()
        engine = self.engine("performance", [persistent])
        engine.process(self.request, jpeg(), self.document)
        engine.process(self.request, jpeg(), self.document)
        self.assertEqual(engine.starts, 1)
        self.assertFalse(persistent.closed)
        self.assertEqual(persistent.requests[0][2], persistent.requests[2][2])
        engine.close()
        self.assertTrue(persistent.closed)

    def test_worker_failure_recovery_and_multiple_faces(self):
        broken = FakeWorker(fail=True)
        healthy = FakeWorker(faces=2)
        engine = self.engine("performance", [broken, healthy])
        with self.assertRaises(WorkerError) as caught:
            engine.process(self.request, jpeg(), self.document)
        self.assertEqual(caught.exception.code, "timeout")
        self.assertTrue(broken.killed)
        self.assertIsNone(engine.worker)
        reply = engine.process(self.request, jpeg(), self.document)
        self.assertEqual(len(reply.faces), 2)
        self.assertEqual(engine.starts, 2)
        engine.close()

    def test_empty_gallery_reason_and_threshold_required(self):
        empty = self.gallery.snapshot()
        empty["people"] = []
        empty["indexes"]["active"]["entries"] = []
        empty["indexes"]["backup"]["entries"] = []
        worker = FakeWorker()
        engine = self.engine("economy", [worker])
        reply = engine.process(self.request, jpeg(), empty)
        self.assertEqual(reply.reason, "gallery_empty")
        self.assertIsNone(reply.faces[0].person_id)
        worker = FakeWorker()
        from gallery import GalleryError
        engine = NativeEngine(self.root, self.info, mode="economy", threshold=None,
                              worker_factory=lambda: worker)
        with self.assertRaises(GalleryError) as caught:
            engine.process(self.request, jpeg(), self.document)
        self.assertEqual(caught.exception.code, "threshold_required")

    def test_reference_extraction_single_face(self):
        worker = FakeWorker()
        with patch("native.NativeWorker", return_value=worker):
            vector = extract_reference(self.root, self.info, jpeg())
        self.assertEqual(len(vector), 256)
        self.assertAlmostEqual(vector[0], 1.0, places=5)
        multi = FakeWorker(faces=2)
        with patch("native.NativeWorker", return_value=multi):
            with self.assertRaises(WorkerError) as caught:
                extract_reference(self.root, self.info, jpeg())
        self.assertEqual(caught.exception.code, "multiple_faces")
        none = FakeWorker(faces=0)
        with patch("native.NativeWorker", return_value=none):
            with self.assertRaises(WorkerError) as caught:
                extract_reference(self.root, self.info, jpeg())
        self.assertEqual(caught.exception.code, "no_face")


@unittest.skipUnless(os.name == "posix", "POSIX pipe protocol test")
class PipeProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.runtime = Path(self.temp.name) / "runtime"
        self.runtime.mkdir()
        (self.runtime / "lib").mkdir()

    def script(self, mode="ok"):
        body = """#!/usr/bin/env python3
import struct, sys, time
if MODE == 'blocked':
    time.sleep(5)
    sys.exit()
while True:
    header = sys.stdin.buffer.read(64)
    if len(header) < 64:
        break
    magic, series, request, frame, op, h, w = struct.unpack('<4s16s16s16sIII', header)
    payload = sys.stdin.buffer.read(3 * h * w)
    if len(payload) != 3 * h * w:
        break
    if MODE == 'timeout':
        time.sleep(2)
    out_header = header
    if MODE == 'correlation':
        out_header = b'X' + header[1:]
    vector = struct.pack('<256f', *([1.0] + [0.0] * 255))
    sys.stdout.buffer.write(out_header + vector)
    sys.stdout.buffer.flush()
""".replace("MODE", repr(mode))
        engine = self.runtime / "lfr-engine"
        engine.write_text(body, encoding="utf-8")
        engine.chmod(stat.S_IRWXU)
        return engine

    def test_full_input_pipe_times_out(self):
        import time
        self.script("blocked")
        worker = NativeWorker(self.runtime)
        self.addCleanup(worker.kill)
        start = time.monotonic()
        with self.assertRaises(WorkerError) as caught:
            worker.request(2, Image.new("RGB", (640, 640)), uuid4(), uuid4(), uuid4(), timeout=.15)
        self.assertEqual(caught.exception.code, "timeout")
        self.assertLess(time.monotonic() - start, 3)

    def test_short_writes(self):
        self.script()
        worker = NativeWorker(self.runtime)
        self.addCleanup(worker.kill)
        write = os.write
        with patch("native.os.write", side_effect=lambda fd, data: write(fd, data[:1031])):
            vector = worker.request(1, Image.new("RGB", (128, 128)), uuid4(), uuid4(), uuid4(), timeout=3)
        self.assertEqual(vector[0], 1)

    def test_roundtrip_correlation_and_timeout(self):
        self.script("ok")
        worker = NativeWorker(self.runtime)
        image = Image.new("RGB", (128, 128))
        request = Request(uuid4(), "camera.fixture", 1)
        vector = worker.request(1, image, request.series_id, request.request_id,
                                request.frame_id, timeout=2)
        self.assertEqual(vector.shape, (256,))
        self.assertEqual(vector[0], 1.0)
        worker.close()

        self.script("correlation")
        worker = NativeWorker(self.runtime)
        with self.assertRaises(WorkerError) as caught:
            worker.request(1, image, request.series_id, request.request_id,
                           request.frame_id, timeout=2)
        self.assertEqual(caught.exception.code, "correlation")
        worker.kill()

        self.script("timeout")
        worker = NativeWorker(self.runtime)
        with self.assertRaises(WorkerError) as caught:
            worker.request(1, image, request.series_id, request.request_id,
                           request.frame_id, timeout=0.2)
        self.assertEqual(caught.exception.code, "timeout")
        worker.kill()


class TestReadOnlyProjection(unittest.TestCase):
    def test_private_projection(self):
        from engine import Face, Reply
        from native import test_result
        request = Request(uuid4(), "upload", 1)
        pid = uuid4()
        doc = {"people": [{"person_id": str(pid), "enabled": True, "name": "Ada",
                           "category_id": "known", "references": ["sensitive"]}]}
        reply = Reply(request, 100, 100, (
            Face(uuid4(), pid, .72, (10, 10, 50, 50)),
            Face(uuid4(), None, .21, (50, 50, 80, 80))))
        result = test_result(request, reply, doc)
        self.assertNotIn("sensitive", str(result))
        self.assertEqual(result["faces"][0]["name"], "Ada")
        self.assertEqual(result["faces"][1], {"box": [50, 50, 80, 80], "category": "unknown"})
        with self.assertRaises(ValueError):
            test_result(Request(uuid4(), "upload", 1), reply, doc)
        doc["people"][0]["enabled"] = False
        with self.assertRaises(KeyError):
            test_result(request, reply, doc)
