"""Small HTTPS client for NetEase Cloud Music's web endpoints."""
import base64
import json
import os
import secrets
import string
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import httpx
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

CONFIG = Path.home() / ".config" / "netease-music-mcp"
SESSION = CONFIG / "session.json"
# This is the public modulus used by the NetEase web player.
MODULUS = int(
    "00e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b72515"
    "2b3ab17a876aea8a5aa76d2e417629ec4ee341f56135fccf695280104e0312ecb"
    "da92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424d81"
    "3cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7", 16)


def save(path: Path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf8", delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def load(path: Path):
    return json.loads(path.read_text(encoding="utf8"))


def encode(data):
    # WEAPI wire format. No application credentials are embedded.
    key = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16)).encode()
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    for k in (b"0CoJUm6Qyw8W8jud", key):
        cipher = AES.new(k, AES.MODE_CBC, b"0102030405060708")
        body = base64.b64encode(cipher.encrypt(pad(body, 16)))
    wrapped = pow(int.from_bytes(key[::-1], "big"), 65537, MODULUS)
    return {"params": body.decode(), "encSecKey": format(wrapped, "0256x")}


class ServiceError(RuntimeError):
    pass


class Client:
    def __init__(self, authenticated=True):
        cookies = load(SESSION)["cookies"] if authenticated and SESSION.is_file() else {}
        self.http = httpx.Client(base_url="https://music.163.com", timeout=20, cookies=cookies,
                                headers={"Referer": "https://music.163.com/",
                                         "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"})

    def close(self):
        self.http.close()

    def call(self, route, **kwargs):
        csrf = {c.name: c.value for c in self.http.cookies.jar}.get("__csrf", "")
        try:
            response = self.http.post("/weapi/" + route, params={"csrf_token": csrf},
                                      data=encode({**kwargs, "csrf_token": csrf}))
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            raise ServiceError(f"{route} {type(exc).__name__} HTTP {status}") from None
        if not isinstance(data, dict) or data.get("code") not in (200, 800, 801, 802, 803):
            raise ServiceError(f"{route} service code {data.get('code') if isinstance(data, dict) else 'unknown'}")
        return data

    def user_id(self):
        profile = self.call("w/nuser/account/get").get("profile") or {}
        if not profile.get("userId"):
            raise ServiceError("请使用网易云音乐 App 扫码登录")
        return int(profile["userId"])

    def owned(self):
        uid = self.user_id()
        found, seen = [], set()
        while True:
            page = self.call("user/playlist", uid=uid, offset=len(seen), limit=100, includeVideo=True)
            entries = page.get("playlist")
            if not isinstance(entries, list) or (not entries and page.get("more")):
                raise ServiceError("网易云歌单分页不完整")
            for p in entries:
                if p["id"] in seen:
                    raise ServiceError("歌单列表在分页时变化")
                seen.add(p["id"])
                if p.get("userId") == uid and not p.get("subscribed"):
                    found.append({k: p.get(k) for k in ("id", "name", "trackCount", "privacy", "specialType")})
            if not page.get("more"):
                return found

    def playlist(self, playlist_id):
        p = self.call("v6/playlist/detail", id=playlist_id, n=100000, s=0)["playlist"]
        ids = [int(t["id"]) for t in p.get("trackIds") or []]
        if p["id"] != playlist_id or len(ids) != len(set(ids)) or len(ids) != p["trackCount"]:
            raise ServiceError("网易云曲目清单不完整，已暂停")
        return {"id": p["id"], "name": p["name"], "owner": p["userId"],
                "privacy": p.get("privacy"), "track_ids": ids}

    def details(self, ids):
        rows = []
        for i in range(0, len(ids), 100):
            group = ids[i:i+100]
            try:
                result = self.call("v3/song/detail", c=json.dumps([{"id": x} for x in group]),
                                   ids=json.dumps(group))
            except ServiceError as exc:
                if str(exc) == "v3/song/detail service code 404":
                    continue
                raise
            rows.extend(track(s) for s in result["songs"])
        return rows

    def create_private(self, name):
        if not name.strip() or len(name) > 40:
            raise ValueError("请提供 1 至 40 个字符的歌单名")
        return int(self.call("playlist/create", name=name, privacy=10, type="NORMAL")["playlist"]["id"])

    def change(self, pid, ids, op):
        if op not in ("add", "update") or not ids or len(ids) != len(set(ids)):
            raise ValueError("仅允许添加或整单排序，曲目 ID 必须唯一")
        self.call("playlist/manipulate/tracks", pid=pid, op=op,
                  trackIds=json.dumps(ids, separators=(",", ":")), imme="true")

    def search(self, query, limit=20):
        result = self.call("search/get", s=query, type=1, limit=limit, offset=0).get("result")
        if not isinstance(result, dict) or ("songs" not in result and result.get("songCount") != 0):
            raise ServiceError("搜索结果缺失或格式异常")
        return [track(s) for s in result.get("songs") or []]


def track(s):
    timestamp = s.get("publishTime") or 0
    released = datetime.fromtimestamp(timestamp / 1000, timezone(timedelta(hours=8))) if timestamp > 0 else None
    return {"id": int(s["id"]), "name": s["name"],
            "track_number": int(s.get("no") or 0),
            "release": released.date().isoformat() if released else "",
            "artists": [a["name"] for a in s.get("ar", s.get("artists", []))],
            "duration_ms": int(s.get("dt") or s.get("duration") or 0),
            "album": (s.get("al") or s.get("album") or {}).get("name", ""),
            "aliases": (s.get("alia") or s.get("alias") or []) + (s.get("tns") or [])}
