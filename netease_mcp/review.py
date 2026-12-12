"""Add explicitly reviewed pairs to a plan while preserving every existing match."""
import argparse
from contextlib import closing
from copy import deepcopy
from pathlib import Path

from .client import Client, load
from .matching import _metadata
from .plan import finalize


def revised(plan, decisions, client, output):
    rows = deepcopy(plan["rows"])
    by_source = {(r["source"]["id"], r["source"]["type"]): r for r in rows}
    reserved = set(plan["target_ids"])
    checks = {}
    for pair in decisions:
        row = by_source[(pair["source_id"], pair["source_type"])]
        tid = pair["target_id"]
        reason = pair["reason"].strip()
        if not reason or row["target_id"] or tid in reserved or tid not in row["candidate_ids"]:
            raise ValueError("复核结果无依据、发生重复或超出已检索候选")
        chosen = next(c for c in row["candidates"] if c["id"] == tid)
        source = row["source"]
        a, _, _, _, tags = _metadata(source)
        b, _, _, _, other = _metadata(chosen)
        if (not a or a != b or tags != other or not source["duration_ms"]
                or abs(source["duration_ms"] - chosen["duration_ms"]) > 2000):
            raise ValueError(f"复核候选 {tid} 的曲名、时长或版本仍有冲突")
        checks[tid] = chosen
        reserved.add(tid)
        candidates = [chosen] + [c for c in row["candidates"] if c["id"] != tid]
        row.update(status="matched", target_id=tid, reason="逐曲复核 · " + reason,
                   candidates=candidates, candidate_ids=[c["id"] for c in candidates])
    details = {c["id"]: c for c in client.details(list(checks))}
    for tid, chosen in checks.items():
        if tid not in details or any(chosen[key] != details[tid][key]
                                     for key in ("name", "artists", "duration_ms", "album")):
            raise ValueError(f"复核候选 {tid} 的在线信息与记录不符或无法取得")
    return finalize(rows, {"playlist_id": plan["source_id"], "name": plan["name"]}, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("plan", "decisions", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    with closing(Client()) as client:
        client.user_id()
        revised(load(args.plan), load(args.decisions), client, args.output)
