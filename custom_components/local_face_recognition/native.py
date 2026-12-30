"""Local Retail 0095 + YuNet worker adapter with the verified LFR2 pipe protocol."""

import math
import os
from pathlib import Path
import selectors
import struct
import subprocess
import threading
import time
from uuid import UUID, uuid4
import numpy as np
from PIL import Image
try:
    from . import frames
    from .engine import Face, Reply
    from .gallery import ENGINE_KEYS, GalleryError, match_people
    from .runtime import RuntimeProblem, ensure_executable
except ImportError:  # public unit tests import modules from the component directory
    import frames
    from engine import Face, Reply
    from gallery import ENGINE_KEYS, GalleryError, match_people
    from runtime import RuntimeProblem, ensure_executable

HEADER = struct.Struct("<4s16s16s16sIII")
REQUEST_TIMEOUT = 15.0
DETECTION_THRESHOLD = 0.8
TARGET = np.array([
    [.31556875, .4615741071], [.6826229167, .4615741071],
    [.5002625, .6405053571], [.349471875, .8246919643],
    [.6534364583, .8246919643],
]) * 128


class WorkerError(Exception):
    def __init__(self, code, message=None):
        super().__init__(message or code)
        self.code = code


def _uuid_bytes(value):
    if isinstance(value, UUID):
        return value.bytes
    if isinstance(value, (bytes, bytearray)) and len(value) == 16:
        return bytes(value)
    if isinstance(value, str):
        return UUID(value).bytes
    raise ValueError("uuid")


def header_for(op, height, width, series_id, request_id, frame_id):
    return HEADER.pack(b"LFR2", _uuid_bytes(series_id), _uuid_bytes(request_id),
                       _uuid_bytes(frame_id), op, height, width)


def align(image, points):
    src = np.asarray(points, dtype=float)
    if src.shape != (5, 2) or not np.isfinite(src).all():
        raise ValueError("landmarks")
    design = [row for x, y in TARGET for row in ((x, -y, 1, 0), (y, x, 0, 1))]
    a, b, x, y = np.linalg.lstsq(design, src.ravel(), rcond=None)[0].round(11)
    if a * a + b * b < .001:
        raise ValueError("degenerate")
    return image.transform((128, 128), Image.Transform.AFFINE,
                           (a, -b, x + .5 * (1 - a + b), b, a, y + .5 * (1 - b - a)),
                           Image.Resampling.BILINEAR)


def overlap(a, b):
    def area(r):
        return max(0, r[2] - r[0]) * max(0, r[3] - r[1])
    common = area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])
    return common / max(1, area(a) + area(b) - common)


def unpack(data, h, w, dw, dh, width, height, threshold):
    faces = []
    pos = 0
    for stride in (8, 16, 32):
        n = (h // stride) * (w // stride)
        rows = []
        for size in (1, 1, 4, 10):
            rows.append(data[pos:pos + n * size].reshape(n, size))
            pos += n * size
        cls, obj, box, pts = rows
        score = np.sqrt(cls.clip(0, 1) * obj.clip(0, 1)).ravel()
        for i in np.flatnonzero(score >= threshold):
            cy, cx = divmod(int(i), w // stride)
            x, y, u, v = box[i]
            if max(abs(u), abs(v)) > 12:
                continue
            sx, sy = stride * width / dw, stride * height / dh
            x, y = (x + cx) * sx, (y + cy) * sy
            rx, ry = math.exp(u) * sx / 2, math.exp(v) * sy / 2
            rect = [max(0, math.floor(x - rx)), max(0, math.floor(y - ry)),
                    min(width, math.ceil(x + rx)), min(height, math.ceil(y + ry))]
            if rect[2] <= rect[0] or rect[3] <= rect[1]:
                continue
            points = (pts[i].reshape(5, 2) + [cx, cy]) * [sx, sy]
            faces.append((float(score[i]), rect, points))
    kept = []
    for item in sorted(faces, key=lambda f: -f[0])[:5000]:
        if all(overlap(item[1], k[1]) <= .3 for k in kept):
            kept.append(item)
            if len(kept) > 32:
                raise ValueError("face limit")
    return kept


def _write_exact(stream, payload, deadline):
    """A stalled child must not pin an HA executor thread on a full pipe."""
    fd = stream.fileno()
    os.set_blocking(fd, False)
    view = memoryview(payload)
    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_WRITE)
        while view:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise WorkerError("timeout")
            try:
                sent = os.write(fd, view)
            except BlockingIOError:
                continue
            if not sent:
                raise WorkerError("worker_closed")
            view = view[sent:]


def _read_exact(stream, length, deadline):
    if length <= 0:
        return b""
    if os.name == "posix":
        fd = stream.fileno()
        selector = selectors.DefaultSelector()
        chunks = []
        remaining = length
        try:
            selector.register(fd, selectors.EVENT_READ)
            while remaining:
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    raise WorkerError("timeout")
                events = selector.select(timeout)
                if not events:
                    raise WorkerError("timeout")
                chunk = os.read(fd, remaining)
                if not chunk:
                    raise WorkerError("worker_closed")
                chunks.append(chunk)
                remaining -= len(chunk)
        finally:
            selector.close()
        return b"".join(chunks)
    chunks = []
    remaining = length
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            raise WorkerError("worker_closed")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class NativeWorker:
    """Synchronous persistent child process. Safe to call from an executor."""

    def __init__(self, runtime_dir):
        self.runtime_dir = Path(runtime_dir)
        self.process = None

    @property
    def alive(self):
        return self.process is not None and self.process.poll() is None

    def start(self):
        if self.alive:
            return
        try:
            engine = ensure_executable(self.runtime_dir)
        except RuntimeProblem as error:
            raise WorkerError(error.code) from error
        env = {"LD_LIBRARY_PATH": str(self.runtime_dir / "lib"), "OMP_NUM_THREADS": "1"}
        try:
            self.process = subprocess.Popen(
                [str(engine), "retail0095", "--pipe"], cwd=self.runtime_dir, env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except OSError as error:
            raise WorkerError("execution_denied" if isinstance(error, PermissionError)
                              else "start_failed") from error

    def close(self):
        process, self.process = self.process, None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        for stream in (process.stdout,):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass

    def kill(self):
        process, self.process = self.process, None
        if process is None:
            return
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        for stream in (process.stdin, process.stdout):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass

    def request(self, op, image, series_id, request_id, frame_id, *, timeout=REQUEST_TIMEOUT):
        self.start()
        width, height = image.size
        if op == 2 and (height < 32 or width < 32 or height > 1280 or width > 1280
                        or height % 32 or width % 32):
            raise WorkerError("size")
        if op == 1 and (height != 128 or width != 128):
            raise WorkerError("size")
        header = header_for(op, height, width, series_id, request_id, frame_id)
        raw = np.asarray(image, dtype=np.uint8)
        if raw.ndim != 3 or raw.shape[2] != 3:
            raise WorkerError("pixels")
        pixels = raw[:, :, ::-1].transpose(2, 0, 1).tobytes()
        count = 256 if op == 1 else 16 * sum((height // s) * (width // s) for s in (8, 16, 32))
        deadline = time.monotonic() + timeout
        try:
            if self.process is None or self.process.stdin is None or self.process.stdout is None:
                raise WorkerError("worker_closed")
            _write_exact(self.process.stdin, header + pixels, deadline)
            echoed = _read_exact(self.process.stdout, HEADER.size, deadline)
            if echoed != header:
                raise WorkerError("correlation")
            payload = _read_exact(self.process.stdout, count * 4, deadline)
        except WorkerError:
            raise
        except (BrokenPipeError, ConnectionError, OSError, ValueError) as error:
            raise WorkerError("worker_closed") from error
        vector = np.frombuffer(payload, dtype="<f4")
        if vector.size != count or not np.isfinite(vector).all():
            raise WorkerError("invalid_output")
        return vector


class NativeEngine:
    """Recognition adapter used by Home Assistant's executor thread."""

    def __init__(self, root, info, *, mode="economy", detector_side="640", roi=None,
                 threshold=None, margin=0.0, timeout=REQUEST_TIMEOUT, worker_factory=None):
        self.root = Path(root)
        self.info = info
        self.runtime_dir = self.root / "runtime"
        if mode not in ("economy", "performance"):
            raise ValueError("mode")
        if str(detector_side) not in ("640", "1280"):
            raise ValueError("detector_side")
        self.mode = mode
        self.detector_side = int(detector_side)
        self.roi = roi
        self.threshold = threshold
        self.margin = margin
        self.timeout = timeout
        self.worker_factory = worker_factory or (lambda: NativeWorker(self.runtime_dir))
        self.worker = None
        self.starts = 0
        self._lock = threading.RLock()

    def _worker(self):
        if self.worker is None or not self.worker.alive:
            self._drop(kill=True)
            worker = self.worker_factory()
            worker.start()
            self.worker = worker
            self.starts += 1
        return self.worker

    def _drop(self, *, kill=False):
        worker, self.worker = self.worker, None
        if worker is None:
            return
        try:
            if kill:
                worker.kill()
            else:
                worker.close()
        except Exception:
            pass

    def abort(self):
        with self._lock:
            self._drop(kill=True)

    def close(self):
        with self._lock:
            self._drop(kill=False)

    def _detect_embeddings(self, worker, crop, request):
        deadline = time.monotonic() + self.timeout

        def remaining():
            budget = deadline - time.monotonic()
            if budget <= 0:
                raise WorkerError("timeout")
            return budget

        side = self.detector_side
        small = crop.copy()
        small.thumbnail((side, side))
        dw, dh = small.size
        if min(dw, dh) < 32:
            raise ValueError("small")
        w, h = ((d + 31) // 32 * 32 for d in (dw, dh))
        padded = Image.new("RGB", (w, h))
        padded.paste(small)
        raw = worker.request(2, padded, request.series_id, request.request_id,
                             request.frame_id, timeout=remaining())
        detections = unpack(raw, h, w, dw, dh, crop.width, crop.height, DETECTION_THRESHOLD)
        results = []
        for confidence, box, points in detections:
            aligned = align(crop, points)
            vector = worker.request(1, aligned, request.series_id, request.request_id,
                                    request.frame_id, timeout=remaining())
            norm = float(np.linalg.norm(vector))
            if not math.isfinite(norm) or abs(norm - 1.0) > 1e-4:
                raise WorkerError("invalid_output")
            results.append((confidence, box, points, vector))
        return results

    def _recognize(self, request, jpeg, document):
        if self.threshold is None:
            raise GalleryError("threshold_required")
        metadata = (document or {}).get("engine")
        if metadata is not None and any(metadata.get(k) != self.info.engine.get(k)
                                        for k in ENGINE_KEYS):
            raise GalleryError("engine_mismatch")
        image = frames.load_image(jpeg)
        if self.roi is not None:
            crop, box = frames.crop_roi(image, self.roi)
        else:
            crop, box = image, (0, 0, image.width, image.height)
        if crop.width < 32 or crop.height < 32:
            raise ValueError("roi")
        worker = self._worker()
        detections = self._detect_embeddings(worker, crop, request)
        people = (document or {}).get("people", [])
        faces = []
        for confidence, det_box, points, vector in detections:
            ranking = []
            decision = match_people(people, vector.tolist(), self.threshold,
                                    self.margin, self.info.engine["vector_dim"], ranking=ranking)
            x1 = max(0, min(image.width - 1, int(det_box[0] + box[0])))
            y1 = max(0, min(image.height - 1, int(det_box[1] + box[1])))
            x2 = max(x1 + 1, min(image.width, int(det_box[2] + box[0])))
            y2 = max(y1 + 1, min(image.height, int(det_box[3] + box[1])))
            private = tuple((ranking + [None, None])[:2])
            if decision["person_id"] is not None:
                faces.append(Face(uuid4(), UUID(decision["person_id"]),
                                  float(decision["score"]), (x1, y1, x2, y2), private, decision["reason"]))
            else:
                faces.append(Face(uuid4(), None, 0.0, (x1, y1, x2, y2), private, decision["reason"]))
        reason = "gallery_empty" if detections and decision_empty(people) else None
        # Kept explicit: rejected faces equal the detected face count minus accepted matches.
        return Reply(request, image.width, image.height, tuple(faces), diagnostic=False, reason=reason)

    def process(self, request, jpeg, document):
        with self._lock:
            try:
                return self._recognize(request, jpeg, document)
            except BaseException:
                self._drop(kill=True)
                raise
            finally:
                if self.mode == "economy":
                    self._drop(kill=False)


def decision_empty(people):
    return not any(person.get("enabled") and person.get("references") for person in people)


def extract_reference(root, info, jpeg, *, detector_side="640", timeout=REQUEST_TIMEOUT):
    """Detect and embed exactly one face from an uploaded reference image."""
    image = frames.load_image(jpeg)
    worker = NativeWorker(Path(root) / "runtime")
    try:
        worker.start()
        engine = NativeEngine(root, info, mode="economy", detector_side=detector_side,
                              timeout=timeout, worker_factory=lambda: worker)
        request = type("Req", (), {
            "series_id": uuid4(), "request_id": uuid4(), "frame_id": uuid4(),
        })()
        detections = engine._detect_embeddings(worker, image, request)
        if not detections:
            raise WorkerError("no_face")
        if len(detections) != 1:
            raise WorkerError("multiple_faces")
        vector = detections[0][3]
        norm = float(np.linalg.norm(vector))
        if not math.isfinite(norm) or abs(norm - 1.0) > 1e-4:
            raise WorkerError("invalid_output")
        return [round(float(value) / norm, 12) for value in vector]
    except WorkerError:
        worker.kill()
        raise
    finally:
        worker.close()


def test_result(request, reply, document):
    """Project validated observations onto a private, read-only UI response."""
    try:
        from .engine import validate
    except ImportError:
        from engine import validate
    validate(request, reply)
    people = {p["person_id"]: p for p in document["people"] if p["enabled"]}
    faces = []
    for face in reply.faces:
        item = {"box": list(face.bbox), "category": "unknown"}
        if face.person_id is not None:
            person = people[str(face.person_id)]
            item.update(name=person["name"], category=person["category_id"],
                        score=face.score, person_id=str(face.person_id))
        faces.append(item)
    return dict(width=reply.width, height=reply.height, faces=faces, reason=reply.reason)
