from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"custom_components/local_face_recognition"))
from series import settings, Votes


def row(n, *people):
    matches = [dict(person_id=p, person_name=p, category_id="known", category_name="Known",
                    score=n/10) for p in people]
    return dict(matches=matches, status="recognized" if people else "nofaces", frame_id=n,
                request_id=n, correlation_id=n, observed_at=n, faces_count=len(people))


class Burst(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(settings({"frame_count":1})["confirmations"],1)
        for options in ({"delay_seconds":-1}, {"frame_count":2.5}, {"frame_count":31},
                        {"interval_ms":0}, {"confirmations":3,"frame_count":2}):
            with self.assertRaises(ValueError):
                settings(options)

    def test_approach(self):
        votes=Votes(2)
        for n in range(1,6):
            self.assertFalse(votes.add(row(n), None))
        self.assertFalse(votes.add(row(6,"P"),b"a"))
        self.assertTrue(votes.add(row(7,"P"),b"b"))
        self.assertEqual(votes.finish()["frame_id"],7)
        self.assertEqual(votes.finish()["matches"][0]["confirmed_frames"],2)

    def test_duplicates_and_different_people(self):
        votes=Votes(2)
        votes.add(row(1,"A","A"),b"same")
        votes.add(row(2,"A"),b"same")
        votes.add(row(3,"B"),b"other")
        votes.add(row(4),None)
        self.assertEqual(votes.finish()["status"],"unknown")
        self.assertEqual(votes.finish()["matches"],[])

    def test_multiple_people(self):
        votes=Votes(2)
        for n, people in enumerate([("A","B"),("A",),("B",)],1):
            votes.add(row(n,*people),n)
        self.assertEqual([(m["person_id"],m["frame_id"]) for m in votes.finish()["matches"]],
                         [("B",3),("A",2)])
