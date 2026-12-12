"""Read an owned QQ Music playlist twice and save a private ordered snapshot."""

import argparse
import asyncio
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path


def _pairs(songs):
    return [(song["id"], song.get("type", 0)) for song in songs]


async def _entry(client, playlist_id):
    listing = await client.list_my_playlists()
    found = [p for p in listing["playlists"] if p["playlist_id"] == playlist_id]
    if not listing["complete"] or len(found) != 1:
        raise RuntimeError("QQ 自建歌单列表不完整，或目标 ID 不唯一。")
    return found[0]


async def _read(client, entry):
    rows, counts = [], []
    # Advance by the returned size because QQ may cap a 500-song request.
    while True:
        page = await client._musicu("music.srfDissInfo.DissInfo", "CgiGetDiss", {
            "disstid": entry["playlist_id"], "dirid": 0, "song_begin": len(rows),
            "song_num": 500, "tag": True, "userinfo": True,
            "orderlist": True, "onlysonglist": False,
        })
        songs = page.get("songlist")
        total = page.get("total_song_num")
        if not isinstance(songs, list) or type(total) is not int or total != entry["song_count"]:
            raise RuntimeError("QQ 歌单数量变化或响应异常。")
        rows.extend(songs)
        counts.append(len(songs))
        if len(rows) == total and not page.get("hasmore"):
            break
        if not songs or len(rows) >= total:
            raise RuntimeError("QQ 歌单分页结果不一致。")
    if len(set(_pairs(rows))) != len(rows):
        raise RuntimeError("QQ 歌单出现重复录音 ID，请核实分页。")
    return rows, counts


def _track(song):
    name = song["name"]
    title = song.get("title") or name
    artists = song.get("singer") or []
    return {
        "id": song["id"], "type": song.get("type", 0), "mid": song.get("mid", ""),
        "name": name, "title": title,
        "aliases": [title] if title != name else [],
        "artists": [a["name"] for a in artists],
        "artist_titles": [a.get("title") or a["name"] for a in artists],
        "album": (song.get("album") or {}).get("name", ""),
        "album_mid": (song.get("album") or {}).get("mid", ""),
        "track_number": int(song.get("index_album") or 0),
        "release": song.get("time_public") or "",
        "duration_ms": int(song.get("interval") or 0) * 1000,
    }


def _compare(state_path, playlist_id, songs):
    if not state_path.is_file():
        return None
    state = json.loads(state_path.read_text(encoding="utf-8"))
    path = state.get("latest_verified_master_manifest")
    if not path or state.get("master_playlist_id") != playlist_id:
        return None
    manifest = state_path.parent / path
    if not manifest.is_file():
        return None
    previous = json.loads(manifest.read_text(encoding="utf-8"))
    if previous.get("source_playlist_id") != playlist_id:
        raise ValueError("QQ 本地清单的歌单 ID 和增量状态不一致。")
    before = _pairs(row["song"] for row in previous["rows"])
    after = _pairs(songs)
    shared = set(before).intersection(after)
    return {
        "previous_count": len(before),
        "added": [item for item in after if item not in shared],
        "removed": [item for item in before if item not in shared],
        "shared_order_changed": (
            [item for item in before if item in shared] != [item for item in after if item in shared]
        ),
    }


async def capture(playlist_id: int, state_path: Path | None = None) -> dict:
    from qq_music_api import client as qq

    if playlist_id <= 0:
        raise ValueError("请输入 QQ 歌单 ID 正整数。")
    async with qq.QQMusicClient() as client:
        entry = await _entry(client, playlist_id)
        first, first_pages = await _read(client, entry)
        second, second_pages = await _read(client, entry)
        current = await _entry(client, playlist_id)
    if current != entry or _pairs(first) != _pairs(second):
        raise RuntimeError("两次读取的 QQ 歌单信息、成员或顺序不一致，请重新读取。")
    if state_path is None:
        # For the editable QQ package, locate the optional state next to src/.
        state_path = Path(qq.__file__).resolve().parents[2] / "data" / "weekly-galgame-curation-state.json"
    return {
        "playlist_id": playlist_id,
        "name": entry["name"],
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "song_count": len(second),
        "pages": [first_pages, second_pages],
        "manifest_difference": _compare(state_path, playlist_id, second),
        "tracks": [_track(song) for song in second],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("playlist_id", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--state", type=Path, help="QQ Music incremental state JSON")
    args = parser.parse_args()
    snapshot = asyncio.run(capture(args.playlist_id, args.state))
    args.output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=args.output.parent, mode="w", encoding="utf-8", delete=False) as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(snapshot, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, args.output)
    print(json.dumps({k: v for k, v in snapshot.items() if k != "tracks"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
