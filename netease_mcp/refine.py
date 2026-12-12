"""Merge album tracks and batch-check song details against the ordered source."""
import argparse
from contextlib import closing
from pathlib import Path
import time

from .client import Client, load, save
from .matching import match, _metadata
from .plan import finalize


def enrich(client, candidates, cache):
    details = load(cache) if cache.is_file() else {}
    ids = sorted(set(candidates).difference(map(int, details)))
    for start in range(0, len(ids), 100):
        batch = ids[start:start+100]
        songs = client.details(batch)
        if any(s["id"] not in batch for s in songs):
            raise ValueError("详情中出现批次之外的 ID")
        details.update({str(s["id"]): s for s in songs})
        save(cache, details)
        time.sleep(.35)
    return {int(k): v for k, v in details.items()}


def _edition(song, pool, decision):
    """Use the album release and disc track number as independent evidence."""
    if not song.get("release") or not song.get("track_number"):
        return decision
    base, _, _, album, tags = _metadata(song)
    same_place = []
    for row in pool.values():
        if (row.get("release") != song["release"] or row.get("track_number") != song["track_number"]
                or not song["duration_ms"] or not row["duration_ms"]):
            continue
        name, _, _, release, versions = _metadata(row)
        if base and name == base and versions == tags:
            same_place.append((row, bool(album and album == release)))
    if len(same_place) != 1:
        return decision
    row, same_album = same_place[0]
    gap = abs(row["duration_ms"] - song["duration_ms"])
    individual = match(song, [row])
    # Album position identifies the track even when a label or composer
    # rather than the vocalist is listed. Do not infer artist aliases from it.
    exact_track = (same_album and gap <= 1400 and len(base) >= 3
                   and not song["release"].endswith("-01-01"))
    tied = ("多条录音" in decision["reason"] and individual["target_id"] and gap <= 1800)
    if not exact_track and not tied:
        return decision
    if decision["target_id"] is not None:
        if decision["target_id"] != row["id"] and exact_track:
            return {**decision, "status": "review", "target_id": None,
                    "reason": "专辑曲序与署名指向不同候选"}
        return decision
    ids = [row["id"]] + [i for i in decision["candidate_ids"] if i != row["id"]]
    return {"target_id": row["id"], "status": "matched", "score": .98 if exact_track else .91,
            "reason": ("同专辑、发行日、曲序、曲名、版本及时长吻合，保留两端原署名" if exact_track
                       else "同名同歌手同版本，发行日及曲序唯一对应"),
            "candidate_ids": ids[:5]}


def refine(source, plan, albums, output, cache):
    rows = plan["rows"]
    if (source["playlist_id"] != plan["source_id"] or len(source["tracks"]) != len(rows)
            or any(any(song[k] != v for k, v in row["source"].items())
                   for row, song in zip(rows, source["tracks"]))):
        raise ValueError("QQ 歌单发生变化，需重做初筛")
    shortlists = []
    for row, song in zip(rows, source["tracks"]):
        pool = {c["id"]: c for c in row["candidates"]}
        for c in albums.get(song["album"], []):
            if match(song, [c])["candidate_ids"]:
                pool.setdefault(c["id"], c)
        shortlists.append(pool)
    with closing(Client(False)) as client:
        details = enrich(client, {i for pool in shortlists for i in pool}, cache)

    records = []
    for song, row, pool in zip(source["tracks"], rows, shortlists):
        for i in pool:
            if i in details:
                pool[i] = {**details[i], "aliases": list(dict.fromkeys(
                    details[i].get("aliases", []) + pool[i].get("aliases", [])))}
        decision = match(song, list(pool.values()))
        decision = _edition(song, pool, decision)
        if decision["target_id"] and decision["target_id"] not in details:
            decision.update(status="review", target_id=None, reason="网易云未返回该 ID 的曲目详情")
        if row["status"] == "error" and decision["status"] != "matched":
            decision.update(status="error")
        records.append({"source": song, **decision, "errors": row["errors"],
                        "candidates": [pool[i] for i in decision["candidate_ids"]]})
    return finalize(records, source, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "plan", "albums", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    refine(load(args.source), load(args.plan), load(args.albums), args.output,
           args.output.parent / "details.json")
