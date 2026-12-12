"""Search catalogue, cache resumable results, adjudicate duplicate targets."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import threading
import time

from .client import Client, ServiceError, load, save
from .matching import match, queries


def build(source_path, destination, workers=3, extended=False):
    source = load(source_path)
    cache = destination.parent / "search"
    local = threading.local()
    stop = threading.Event()
    lock = threading.Lock()
    failures = 0

    def resolve(song):
        nonlocal failures
        pool = {}
        errors = []
        words = queries(song)[:2]
        if extended and len(words) == 2 and words[0].startswith(words[1]):
            words.append((words[0][len(words[1]):].strip() + " " + words[1]).strip())
        for index, query in enumerate(words):
            if index == 2 and "多条录音" in match(song, list(pool.values()))["reason"]:
                break
            limit = 60 if index == 2 else 20
            key = query if limit == 20 else f"{limit}:{query}"
            file = cache / (sha256(key.encode()).hexdigest() + ".json")
            if not file.is_file():
                if stop.is_set():
                    errors.append("搜索已暂停")
                    break
                if not hasattr(local, "client"):
                    local.client = Client(authenticated=False)
                try:
                    hits = local.client.search(query, limit)
                    save(file, {"query": query, "hits": hits})
                    with lock:
                        failures = 0
                except ServiceError as exc:
                    errors.append(str(exc))
                    with lock:
                        failures += 1
                        if failures >= 6 or any(x in str(exc) for x in ("429", "403", "-462")):
                            stop.set()
                    continue
                finally:
                    time.sleep(0.14)
            pool.update((x["id"], x) for x in load(file)["hits"])
            if match(song, list(pool.values()))["status"] == "matched":
                break
        decision = match(song, list(pool.values()))
        if errors and not pool and decision["status"] != "matched":
            decision["status"] = "error"
        return {"source": song, **decision, "errors": errors,
                "candidates": [pool[i] for i in decision.get("candidate_ids", [])]}

    with ThreadPoolExecutor(max_workers=workers) as executor:
        records = []
        for i, row in enumerate(executor.map(resolve, source["tracks"]), 1):
            records.append(row)
            if i % 100 == 0 and not stop.is_set():
                print(i, dict(Counter(x["status"] for x in records)), flush=True)
    return finalize(records, source, destination)


def finalize(records, source, destination):
    seen = {}
    for row in sorted(records, key=lambda x: -x["score"]):
        tid = row["target_id"]
        if tid is None:
            continue
        if tid in seen:
            row.update(target_id=None, status="review", reason=f"网易云录音与另一条来源重复 ({seen[tid]})")
        else:
            seen[tid] = row["source"]["id"]
    plan = {"source_id": source["playlist_id"], "name": source["name"], "rows": records,
            "counts": dict(Counter(x["status"] for x in records)),
            "target_ids": [x["target_id"] for x in records if x["status"] == "matched"]}
    save(destination, plan)
    print(plan["counts"], flush=True)
    return plan


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--extended", action="store_true", help="补查艺人名在前的搜索结果")
    args = parser.parse_args()
    build(args.source, args.output, args.workers, args.extended)
