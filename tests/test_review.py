from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from netease_mcp.review import revised


class ReviewedPairs(TestCase):
    def setUp(self):
        source = {"id": 10, "type": 0, "name": "Sandcastle", "artists": ["Wave"],
                  "duration_ms": 200000, "album": "May"}
        self.track = dict(source, id=22)
        row = {"source": source, "candidates": [self.track], "candidate_ids": [22],
               "target_id": None, "status": "review", "score": 0.5}
        self.plan = {"source_id": 101, "name": "Music", "rows": [row], "target_ids": []}
        self.pair = {"source_id": 10, "source_type": 0, "target_id": 22, "reason": "same edition"}
        self.client = Mock()
        self.client.details.return_value = [self.track]
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "final.json"

    def test_confirmed(self):
        result = revised(self.plan, [self.pair], self.client, self.path)
        self.assertEqual(result["target_ids"], [22])
        self.assertIsNone(self.plan["rows"][0]["target_id"])

    def test_reject_duplicate_unknown_or_changed(self):
        for pairs in ([self.pair, self.pair], [dict(self.pair, target_id=12)], [dict(self.pair, reason="")]):
            with self.assertRaises(ValueError):
                revised(self.plan, pairs, self.client, self.path)
        self.client.details.return_value = [dict(self.track, name="Sandcastle (インスト)")]
        with self.assertRaises(ValueError):
            revised(self.plan, [self.pair], self.client, self.path)
        self.assertFalse(self.path.exists())
