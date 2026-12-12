from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from netease_mcp.client import ServiceError
from netease_mcp.sync import transfer, create_private, add_tracks, order_tracks


class Fake:
    def __init__(self):
        self.items = {}
        self.writes = []
        self.lost = False
        self.partial = False
        self.uid = 123

    def user_id(self):
        return self.uid

    def owned(self):
        return deepcopy(list(self.items.values()))

    def playlist(self, pid):
        return deepcopy(self.items[pid])

    def create_private(self, name):
        pid = len(self.items) + 1
        self.writes.append(("create", name))
        self.items[pid] = dict(id=pid, name=name, owner=self.uid, privacy=10, track_ids=[])
        if self.lost:
            raise ServiceError("timeout")
        return pid

    def change(self, pid, ids, op):
        self.writes.append((op, ids))
        item = self.items[pid]
        if op == "add":
            item["track_ids"].extend(ids[:1] if self.partial else reversed(ids))
        else:
            item["track_ids"] = ids[:]
        if self.lost:
            raise ServiceError("timeout")


@patch("netease_mcp.sync.time.sleep", return_value=None)
class TestTransfer(TestCase):
    def setUp(self):
        self.client = Fake()
        ids = list(range(1, 226))
        songs = [{"id": n+900} for n in ids]
        self.source = dict(name="test", playlist_id=90, song_count=len(songs), tracks=songs)
        self.plan = dict(name="test", source_id=90, counts={"matched": len(songs)}, target_ids=ids,
                         rows=[dict(source=s, target_id=i, status="matched") for s, i in zip(songs, ids)])
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def sync(self):
        return transfer(self.client, self.source, self.plan, self.folder)

    def test_transfer_order_and_noop(self, _):
        self.assertEqual(self.sync()["added"], 225)
        self.assertEqual(self.client.items[1]["track_ids"], self.plan["target_ids"])
        self.assertEqual([op for op, _ in self.client.writes], ["create", "add", "add", "add", "update"])
        self.assertEqual(self.sync()["added"], 0)
        self.assertEqual(len(self.client.writes), 5)

    def test_unknown_result_is_read_back_once(self, _):
        self.client.lost = True
        self.assertTrue(self.sync()["order_verified"])
        self.assertEqual(len(self.client.writes), 5)

    def test_partial_write_does_not_repeat(self, _):
        self.client.partial = True
        for _ in range(2):
            with self.assertRaises(ServiceError):
                self.sync()
        self.assertEqual(len(self.client.writes), 2)

    def test_different_source_stops_before_creating(self, _):
        self.source["tracks"] = list(reversed(self.source["tracks"]))
        with self.assertRaises(ValueError):
            self.sync()
        self.assertFalse(self.client.writes)

    def test_user_edits_are_not_overwritten(self, _):
        self.sync()
        self.client.items[1]["track_ids"].pop()
        with self.assertRaises(ServiceError):
            self.sync()
        self.assertEqual(len(self.client.writes), 5)

    def test_new_private_target_avoids_collision(self, _):
        create_private(self.client, "test")
        self.assertEqual(self.sync()["name"], "test（QQ 同步）")
        self.assertEqual(self.client.items[1]["track_ids"], [])

    def test_tools_require_ownership_and_complete_order(self, _):
        create_private(self.client, "test")
        add_tracks(self.client, 1, [1, 2])
        add_tracks(self.client, 1, [1, 2])
        with self.assertRaises(ValueError):
            order_tracks(self.client, 1, [1])
        self.client.uid += 1
        with self.assertRaises(ServiceError):
            add_tracks(self.client, 1, [3])
        self.assertEqual(len(self.client.writes), 2)
