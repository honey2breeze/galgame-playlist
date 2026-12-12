"""Write a local Excel-compatible review sheet without cell formulas."""
import argparse
import csv
import os
from pathlib import Path

from .client import load


def _safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def export(plan, path, pending_only=False):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
                   "w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(["QQ 顺序", "QQ ID", "歌名", "歌手", "专辑", "时长（秒）", "匹配状态",
                         "原因", "网易云 ID", "候选链接", "候选歌手", "候选专辑", "候选时长（秒）", "其他候选 ID"])
        for position, row in enumerate(plan["rows"], 1):
            if pending_only and row["status"] == "matched":
                continue
            s = row["source"]
            first = next(iter(row.get("candidates", [])), {})
            label = {"matched": "已匹配", "review": "待核对", "missing": "未找到",
                     "error": "检索异常"}[row["status"]]
            values = [
                position, s["id"], s.get("title") or s["name"], " / ".join(s["artists"]),
                s["album"], s["duration_ms"]/1000, label, row["reason"], row["target_id"] or "",
                f"https://music.163.com/song?id={first['id']}" if first else "",
                " / ".join(first.get("artists", [])), first.get("album", ""),
                first["duration_ms"]/1000 if first else "",
                " / ".join(map(str, row["candidate_ids"][1:])),
            ]
            writer.writerow(map(_safe, values))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pending-only", action="store_true")
    args = parser.parse_args()
    export(load(args.plan), args.output, args.pending_only)
