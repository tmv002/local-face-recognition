import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from gallery import (GalleryError, GalleryStore, match_people, new_document,
                     validate_document)


ENGINE = {
    "engine_id": "retail0095",
    "model_version": "intel-retail-0095-fp16",
    "model_sha256": "1" * 64,
    "preprocessing": "retail0095-align128-bgr-v1",
    "input_side": 128,
    "vector_dim": 256,
    "metric": "cosine_similarity",
    "normalization": "l2",
}


def unit(index, dim=256, weight=1.0):
    vector = [0.0] * dim
    vector[index] = weight
    return vector


def normalized(values):
    norm = math.sqrt(sum(value * value for value in values))
    return [value / norm for value in values]


class Gallery(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / ".storage" / "gallery.json"

    def store(self):
        return GalleryStore(self.path)

    def test_create_multiple_references_centroid_and_disable(self):
        store = self.store()
        known = store.create_person("Alex", "known", ENGINE)
        other = store.create_person("Sam", "well_known", ENGINE)
        store.add_reference(known["person_id"], unit(0), ENGINE)
        store.add_reference(known["person_id"], unit(1), ENGINE)
        store.add_reference(other["person_id"], unit(2), ENGINE)
        listing = store.listing()
        self.assertEqual(len(listing), 2)
        self.assertEqual([len(p["references"]) for p in listing], [2, 1])
        self.assertNotIn("vector", json.dumps(listing))
        # Two references on axes 0 and 1 produce a normalized centroid at 45°.
        store_doc = store.snapshot()
        validate_document(store_doc)
        centroid = normalized([1, 1] + [0] * 254)
        decision = store.match(centroid, threshold=0.99, margin=0.0)
        self.assertEqual(decision["person_id"], known["person_id"])
        self.assertAlmostEqual(decision["score"], 1.0, places=6)
        single = match_people(store_doc["people"], unit(2), threshold=0.99, margin=0.0)
        self.assertEqual(single["person_id"], other["person_id"])
        store.update_person(known["person_id"], enabled=False)
        self.assertIsNone(store.match(centroid, threshold=0.5, margin=0.0)["person_id"])
        listing = store.listing()
        self.assertFalse(next(p for p in listing if p["person_id"] == known["person_id"])["enabled"])
        # Disabled profile references are removed from the active index but remain in profile data.
        document = store.snapshot()
        self.assertTrue(all(entry["person_id"] != known["person_id"]
                            for entry in document["indexes"]["active"]["entries"]))
        self.assertEqual(len(document["people"]), 2)

    def test_threshold_margin_ties_and_categories(self):
        people = [
            {"person_id": "a", "name": "A", "category_id": "known", "enabled": True,
             "references": [{"reference_id": "r1", "created_at": "x", "vector": unit(0)}]},
            {"person_id": "b", "name": "B", "category_id": "well_known", "enabled": True,
             "references": [{"reference_id": "r2", "created_at": "x", "vector": unit(1)}]},
        ]
        self.assertEqual(match_people(people, unit(0), 0.5, 0.0)["person_id"], "a")
        # A vector equally close to both is ambiguous even when margin is zero.
        tie = normalized([1, 1] + [0] * 254)
        decision = match_people(people, tie, 0.5, 0.0)
        self.assertIsNone(decision["person_id"])
        self.assertEqual(decision["reason"], "ambiguous")
        self.assertIsNone(match_people(people, unit(5), 0.5, 0.0)["person_id"])
        self.assertEqual(match_people([], unit(0), 0.5, 0.0)["reason"], "gallery_empty")
        with self.assertRaises(GalleryError):
            match_people(people, unit(0), 0.0, 0.0)
        with self.assertRaises(GalleryError):
            match_people(people, unit(0), 0.5, 1.5)
        # Categories never affect ranking: swapping categories keeps the same winner.
        swapped = [dict(people[0], category_id="well_known"),
                   dict(people[1], category_id="known")]
        self.assertEqual(match_people(swapped, unit(1), 0.5, 0.0)["person_id"], "b")

    def test_engine_binding_and_corruption(self):
        store = self.store()
        person = store.create_person("Alex", "known")
        store.add_reference(person["person_id"], unit(0), ENGINE)
        wrong = dict(ENGINE, model_sha256="2" * 64)
        with self.assertRaises(GalleryError) as caught:
            store.add_reference(person["person_id"], unit(1), wrong)
        self.assertEqual(caught.exception.code, "engine_mismatch")
        with self.assertRaises(GalleryError):
            GalleryStore(self.path).add_reference(person["person_id"], unit(1), wrong)
        with self.assertRaises(GalleryError):
            store.create_person("Wrong", "known", wrong)
        self.path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(GalleryError) as caught:
            GalleryStore(self.path)
        self.assertEqual(caught.exception.code, "gallery_corrupt")

    def test_remove_reference_and_person_scrub_active_and_backup(self):
        store = self.store()
        person = store.create_person("Alex", "known", ENGINE)
        ref_a = store.add_reference(person["person_id"], unit(0), ENGINE)
        ref_b = store.add_reference(person["person_id"], unit(1), ENGINE)
        other = store.create_person("Sam", "well_known", ENGINE)
        other_ref = store.add_reference(other["person_id"], unit(2), ENGINE)
        document = store.snapshot()
        for index in ("active", "backup"):
            keys = {(e["person_id"], e["reference_id"]) for e in document["indexes"][index]["entries"]}
            self.assertIn((person["person_id"], ref_a["reference_id"]), keys)
            self.assertIn((person["person_id"], ref_b["reference_id"]), keys)
        store.remove_reference(person["person_id"], ref_a["reference_id"])
        document = store.snapshot()
        for index in ("active", "backup"):
            keys = {(e["person_id"], e["reference_id"]) for e in document["indexes"][index]["entries"]}
            self.assertNotIn((person["person_id"], ref_a["reference_id"]), keys)
            self.assertIn((person["person_id"], ref_b["reference_id"]), keys)
        generation = document["generation"]
        store.delete_person(person["person_id"])
        document = store.snapshot()
        self.assertEqual(document["generation"], generation + 1)
        for index in ("active", "backup"):
            entries = document["indexes"][index]["entries"]
            self.assertTrue(all(entry["person_id"] != person["person_id"] for entry in entries))
            self.assertIn((other["person_id"], other_ref["reference_id"]),
                          {(e["person_id"], e["reference_id"]) for e in entries})
        self.assertEqual([p["person_id"] for p in document["people"]], [other["person_id"]])
        self.assertNotIn(person["person_id"], self.path.read_text(encoding="utf-8"))

    def test_atomic_write_failure_preserves_last_good_generation(self):
        store = self.store()
        person = store.create_person("Alex", "known", ENGINE)
        store.add_reference(person["person_id"], unit(0), ENGINE)
        before = self.path.read_bytes()
        with patch("gallery.os.replace", side_effect=OSError("simulated crash")):
            with self.assertRaises(OSError):
                store.add_reference(person["person_id"], unit(1), ENGINE)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.glob("*.tmp")), [])
        # The in-memory document was not advanced either.
        self.assertEqual(len(store.listing()[0]["references"]), 1)

    def test_new_document_validates(self):
        document = new_document()
        self.assertEqual(validate_document(document), document)
        with self.assertRaises(GalleryError):
            validate_document(dict(document, schema_version=2))
        with self.assertRaises(GalleryError):
            GalleryStore(self.path).delete_person("missing")
