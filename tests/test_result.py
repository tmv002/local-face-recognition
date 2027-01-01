from pathlib import Path
import sys
import unittest
from uuid import uuid4
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from engine import Face, Reply, Request
from result import build_result, error_result

PERSON = "10000000-0000-4000-8000-000000000001"


def document():
    return {
        "people": [{
            "person_id": PERSON, "name": "Synthetic Known", "category_id": "known",
            "enabled": True, "references": [],
        }]
    }


def forbidden_keys(value):
    bad = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in {"vector", "embedding", "embeddings", "jpeg", "image",
                               "bytes", "content", "gallery_path", "path"}:
                bad.append(key)
            bad.extend(forbidden_keys(child))
    elif isinstance(value, (list, tuple)):
        for child in value:
            bad.extend(forbidden_keys(child))
    return bad


class Results(unittest.TestCase):
    def setUp(self):
        self.request = Request(uuid4(), "camera.fixture", 1)

    def test_diagnostic_preserves_contract(self):
        reply = Reply(self.request, 640, 480, diagnostic=True)
        result = build_result(self.request, reply, None, count=1, elapsed_ms=12)
        self.assertEqual(result["status"], "diagnostic_only")
        self.assertEqual((result["width"], result["height"]), (640, 480))
        self.assertEqual(result["faces_count"], 0)
        self.assertIsNone(result["person_name"])
        self.assertEqual(forbidden_keys(result), [])

    def test_recognized_unknown_nofaces_and_clear(self):
        accepted = Face(uuid4(), __import__("uuid").UUID(PERSON), 0.91234567, (1, 2, 20, 25))
        reply = Reply(self.request, 640, 480, (accepted,))
        result = build_result(self.request, reply, document(), count=1, elapsed_ms=5)
        self.assertEqual(result["status"], "recognized")
        self.assertEqual(result["person_name"], "Synthetic Known")
        self.assertEqual(result["category_id"], "known")
        self.assertEqual(result["score"], 0.912346)
        self.assertEqual(result["matches"][0]["person_id"], PERSON)
        self.assertEqual(result["faces_count"], 1)
        self.assertEqual(result["unknown_count"], 0)
        self.assertEqual(result["correlation_id"], str(self.request.request_id))
        self.assertEqual(forbidden_keys(result), [])

        unknown = Reply(self.request, 640, 480, (Face(uuid4(), None, 0.0, (1, 2, 20, 25)),),
                        reason="below_threshold")
        cleared = build_result(self.request, unknown, document(), count=2, elapsed_ms=4)
        self.assertEqual(cleared["status"], "unknown")
        self.assertIsNone(cleared["person_name"])
        self.assertIsNone(cleared["category_id"])
        self.assertIsNone(cleared["score"])
        self.assertEqual(cleared["matches"], [])
        self.assertEqual(cleared["unknown_count"], 1)
        self.assertEqual(cleared["reason"], "below_threshold")

        empty = build_result(self.request, Reply(self.request, 640, 480), document(),
                             count=3, elapsed_ms=3)
        self.assertEqual(empty["status"], "nofaces")
        self.assertIsNone(empty["person_name"])
        self.assertEqual(empty["faces_count"], 0)
        error = error_result(self.request, 4, "capture_failed")
        self.assertEqual(error["status"], "error")
        self.assertIsNone(error["person_name"])
        self.assertEqual(forbidden_keys(error), [])

    def test_multiple_faces_include_all_accepted_and_count_unknown(self):
        second = "10000000-0000-4000-8000-000000000002"
        doc = {"people": [
            {"person_id": PERSON, "name": "One", "category_id": "known"},
            {"person_id": second, "name": "Two", "category_id": "well_known"},
        ]}
        from uuid import UUID
        faces = (
            Face(uuid4(), UUID(PERSON), 0.91, (0, 0, 10, 10)),
            Face(uuid4(), UUID(second), 0.88, (20, 20, 30, 30)),
            Face(uuid4(), None, 0.0, (40, 40, 50, 50)),
            Face(uuid4(), UUID(PERSON), 0.95, (60, 60, 70, 70)),
        )
        result = build_result(self.request, Reply(self.request, 640, 480, faces), doc,
                              count=1, elapsed_ms=8)
        self.assertEqual(result["status"], "recognized")
        self.assertEqual(result["faces_count"], 4)
        self.assertEqual(result["unknown_count"], 1)
        self.assertEqual({m["person_id"] for m in result["matches"]}, {PERSON, second})
        self.assertEqual(len(result["matches"]), 2)
        self.assertEqual(result["score"], 0.95)
        self.assertEqual(forbidden_keys(result), [])

        # A reply naming a profile no longer in the gallery must not resurrect it.
        missing = Reply(self.request, 640, 480, (Face(uuid4(), UUID(PERSON), 0.99, (1, 2, 20, 25)),))
        stale = build_result(self.request, missing, {"people": []}, count=2, elapsed_ms=2)
        self.assertEqual(stale["status"], "unknown")
        self.assertEqual(stale["unknown_count"], 1)
        self.assertEqual(stale["matches"], [])
        self.assertIsNone(stale["person_name"])
