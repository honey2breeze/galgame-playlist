"""Copy confirmed matches to a dedicated private playlist with readback checks."""
import argparse
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import time

from .client import Client, ServiceError, load, save


def _owned(client, pid):
    uid = client.user_id()
    item = client.playlist(pid)
    if item["id"] != pid or item["owner"] != uid:
        raise ServiceError("目标歌单不属于当前用户")
    return item


def create_private(client, name):
    before = client.owned()
    if any(p["name"] == name for p in before):
        raise ServiceError("已有同名歌单，已暂停创建")
    known = {p["id"] for p in before}
    try:
        pid = client.create_private(name)
    except (ServiceError, KeyError, TypeError, ValueError) as exc:
        # The POST may have reached the server even when its reply was lost.
        time.sleep(1)
        fresh = [p for p in client.owned() if p["id"] not in known and p["name"] == name]
        if len(fresh) != 1:
            raise ServiceError(f"创建未确认，请核查账号歌单后再继续 ({exc})") from None
        pid = fresh[0]["id"]
    current = _owned(client, pid)
    if pid in known or current["privacy"] != 10 or current["name"] != name or current["track_ids"]:
        raise ServiceError("新歌单状态不符，已暂停写入")
    return current


def _change(client, pid, ids, op, expected=None):
    before = _owned(client, pid)
    old = before["track_ids"]
    if expected is not None and before != expected:
        raise ServiceError("目标在写入前发生变化，已停止")
    if not ids or len(ids) != len(set(ids)) or any(type(i) != int or i <= 0 for i in ids):
        raise ValueError("请提供互异的正整数 ID")
    members = set(old)
    if op == "update":
        if set(ids) != members:
            raise ValueError("排序不允许改变歌单成员")
        delta = [] if old == ids else ids
    elif op == "add" and len(ids) <= 100:
        delta = [i for i in ids if i not in members]
    else:
        raise ValueError("一次最多添加 100 首")
    if not delta:
        return before
    error = None
    try:
        client.change(pid, delta, op)
    except ServiceError as exc:
        error = exc
    for delay in (0, 1, 3):
        if delay:
            time.sleep(delay)
        after = _owned(client, pid)
        if any(after[k] != before[k] for k in ("name", "owner", "privacy")):
            raise ServiceError("目标歌单信息在写入期间发生变化")
        actual = after["track_ids"]
        if (op == "update" and actual == ids) or (op == "add" and set(actual) == members.union(delta)):
            return after
        if not members.issubset(actual) or set(actual) - members.union(delta):
            break
    raise ServiceError(f"未通过写后校验，暂停并保留现场 ({error or '成员或顺序不符'})")


def add_tracks(client, pid, ids):
    result = _change(client, pid, ids, "add")
    return {"playlist_id": pid, "count": len(result["track_ids"]), "verified_ids": ids}


def order_tracks(client, pid, ids):
    result = _change(client, pid, ids, "update")
    return {"playlist_id": pid, "count": len(result["track_ids"]), "order_verified": True}


def _validate(source, plan):
    if (source["playlist_id"] != plan["source_id"] or source["name"] != plan["name"]
            or source["tracks"] != [r["source"] for r in plan["rows"]]
            or source["song_count"] != len(plan["rows"])):
        raise ValueError("QQ 歌单与计划不一致，请重建计划")
    ids = [r["target_id"] for r in plan["rows"] if r["status"] == "matched"]
    if (not ids or ids != plan["target_ids"] or len(set(ids)) != len(ids)
            or any(type(i) != int or i <= 0 for i in ids)):
        raise ValueError("计划中没有有效曲目，或存在重复及无效 ID")
    return ids


def transfer(client, source, plan, folder):
    ids = _validate(source, plan)
    uid = client.user_id()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_file = folder / "binding.json"
    run = folder / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    save(run / "intent.json", {"source_id": plan["source_id"], "target_ids": ids,
                               "source_captured_at": source.get("captured_at"), "counts": plan["counts"]})
    if state_file.exists():
        state = load(state_file)
        if state["user_id"] != uid or state["source_id"] != plan["source_id"]:
            raise ServiceError("账号或来源不同，停止同步")
        if not state.get("pid"):
            raise ServiceError("上次创建结果未确认，请人工核对绑定")
        current = _owned(client, state["pid"])
        save(run / "before.json", current)
        if current["privacy"] != 10:
            raise ServiceError("歌单隐私设置有变，暂停同步")
        if current["track_ids"] != state["verified_ids"]:
            # Only accept the exact result of an in-flight operation.
            pending = state.get("pending")
            if not pending or current["track_ids"] != pending.get("ordered", current["track_ids"]) or (
                    set(current["track_ids"]) != set(state["verified_ids"]).union(pending.get("adding", []))):
                raise ServiceError("目标歌曲有手动改动或写入不完整，已保存快照，需核对")
        if not set(current["track_ids"]).issubset(ids):
            raise ServiceError("计划会丢失已有录音，暂停同步")
    else:
        owned = client.owned()
        save(run / "before.json", owned)
        name = plan["name"]
        if any(p["name"] == name for p in owned):
            name = name[:32] + "（QQ 同步）"
        if any(p["name"] == name for p in owned):
            raise ServiceError("目标名均已使用，未覆盖现有歌单")
        state = {"user_id": uid, "source_id": plan["source_id"], "name": name, "verified_ids": []}
        save(state_file, state)
        current = create_private(client, name)
        state["pid"] = current["id"]
        save(run / "created.json", current)
    pid = current["id"]

    def commit_snapshot(item):
        state["verified_ids"] = item["track_ids"]
        state.pop("pending", None)
        save(state_file, state)

    commit_snapshot(current)
    existing = set(current["track_ids"])
    missing = [i for i in ids if i not in existing]
    # NetEase typically inserts a group at the front. Always verify actual order.
    for end in range(len(missing), 0, -100):
        group = missing[max(0, end-100):end]
        state["pending"] = {"adding": group}
        save(state_file, state)
        current = _change(client, pid, group, "add", current)
        save(run / f"added-{len(current['track_ids']):05d}.json", current)
        commit_snapshot(current)
        print("已读回", len(current["track_ids"]), "/", len(ids), flush=True)
        time.sleep(0.5)
    if current["track_ids"] != ids:
        state["pending"] = {"ordered": ids}
        save(state_file, state)
        current = _change(client, pid, ids, "update", current)
        commit_snapshot(current)
    final = _owned(client, pid)
    save(run / "after.json", final)
    if final != current or final["track_ids"] != ids:
        raise ServiceError("最终顺序或成员有变，未确认完成")
    result = {"playlist_id": pid, "name": final["name"], "added": len(missing),
              "total": len(ids), "order_verified": True, "privacy": final["privacy"]}
    save(run / "verified.json", result)
    return result


@contextmanager
def _lock(folder):
    import fcntl
    folder.mkdir(parents=True, mode=0o700, exist_ok=True)
    with (folder / "transfer.lock").open("a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    source, plan = load(args.source), load(args.plan)
    ids = _validate(source, plan)
    print(f"QQ {source['song_count']} 首，确定 {len(ids)} 首", flush=True)
    if args.apply:
        with _lock(args.folder), closing(Client()) as client:
            try:
                print(transfer(client, source, plan, args.folder))
            except ServiceError as exc:
                raise SystemExit(str(exc))


if __name__ == "__main__":
    main()
