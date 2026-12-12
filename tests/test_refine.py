from unittest import TestCase

from netease_mcp.matching import match
from netease_mcp.refine import _edition


class Editions(TestCase):
    def setUp(self):
        self.source = dict(name="Music", album="Winter", artists=["Voice"], duration_ms=251000,
                           track_number=4, release="2010-07-08")

    def decision(self, *tracks):
        return _edition(self.source, {t["id"]: t for t in tracks}, match(self.source, list(tracks)))

    def test_same_track_with_label_credit(self):
        candidate = dict(self.source, id=1, artists=["Studio"])
        self.assertEqual(self.decision(candidate)["target_id"], 1)
        for change in [dict(track_number=0), dict(release=""), dict(name="Music (instrumental)"),
                       dict(album="Winter 2"), dict(duration_ms=254000)]:
            self.assertIsNone(self.decision(dict(candidate, **change))["target_id"])

    def test_same_recording_on_multiple_albums(self):
        a = dict(self.source, id=1, album="Collection One")
        b = dict(a, id=2, album="Collection Two")
        self.assertIsNone(self.decision(a, b)["target_id"])
        b["track_number"] = 1
        self.assertEqual(self.decision(a, b)["target_id"], 1)

    def test_two_tracks_with_conflicting_credits(self):
        a = dict(self.source, id=1, artists=["Another Voice"])
        b = dict(a, id=2, artists=["Different Voice"])
        self.assertIsNone(self.decision(a, b)["target_id"])
