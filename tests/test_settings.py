import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/local_face_recognition"))
from settings import DEFAULT_ROI, effective_options, migrated_options, parse_form


class Settings(unittest.TestCase):
    def test_defaults_and_migration(self):
        self.assertEqual(effective_options({})["engine_mode"], "diagnostic")
        self.assertEqual(effective_options({})["detector_side"], "640")
        self.assertEqual(effective_options({})["mode"], "economy")
        self.assertEqual(effective_options({})["threshold"], None)
        old = {"motion": "trigger.id", "automatic": True}
        migrated = migrated_options(old)
        self.assertEqual(migrated["motion"], "trigger.id")
        self.assertTrue(migrated["automatic"])
        self.assertEqual(migrated["engine_mode"], "diagnostic")
        self.assertEqual(migrated["roi"], DEFAULT_ROI)
        self.assertIsNone(migrated["threshold"])

    def test_valid_form(self):
        opts, errors = parse_form({
            "engine_mode": "native", "detector_side": "1280", "mode": "performance",
            "roi_left": 10, "roi_top": 20, "roi_right": 90, "roi_bottom": 80,
            "threshold": 0.32, "margin": 0.03,
        })
        self.assertEqual(errors, {})
        self.assertEqual((opts["detector_side"], opts["mode"]), ("1280", "performance"))
        self.assertEqual(opts["roi"], {"left": 10.0, "top": 20.0, "right": 90.0, "bottom": 80.0})
        self.assertEqual((opts["threshold"], opts["margin"]), (0.32, 0.03))

    def test_native_requires_explicit_threshold(self):
        opts, errors = parse_form({"engine_mode": "native"})
        self.assertEqual(errors["base"], "threshold_required")
        opts, errors = parse_form({"engine_mode": "diagnostic"})
        self.assertEqual(errors, {})
        self.assertIsNone(opts["threshold"])

    def test_invalid_values(self):
        cases = [
            ({"engine_mode": "other"}, "invalid_engine_mode"),
            ({"detector_side": "960"}, "invalid_detector_side"),
            ({"mode": "cold"}, "invalid_mode"),
            ({"roi_left": 60, "roi_right": 50}, "invalid_roi"),
            ({"threshold": 1.2}, "invalid_threshold"),
            ({"threshold": 0}, "invalid_threshold"),
            ({"margin": -0.1}, "invalid_margin"),
            ({"margin": 2}, "invalid_margin"),
        ]
        for data, expected in cases:
            _, errors = parse_form(data)
            self.assertEqual(errors.get("base"), expected, data)
