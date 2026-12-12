"""Find full NetEase album tracklists for unresolved QQ recordings, read-only."""
import argparse
from collections import Counter
from contextlib import closing
from difflib import SequenceMatcher
from hashlib import sha256
from pathlib import Path
import re
import time
import unicodedata

from .client import Client, ServiceError, load, save, track


def _key(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _short_title(text):
    """Reduce format labels for a second search when the title yielded no album."""
    name = unicodedata.normalize("NFKC", text)
    name = re.sub(r"^(?:(?:PC|PS[2345]|TV)?\s*(?:ゲーム|アニメ)\s*)", "", name, flags=re.I)
    name = re.sub(
        r"(?:オリジナル\s*)?(?:サウンドトラック|ボーカルアルバム|ボーカルコレクション|"
        r"ヴォーカルアルバム|(?:Original\s*)?Sound\s*track|Vocal\s*(?:Album|Collection))\s*$",
        "", name, flags=re.I,
    )
    return name.strip(" 『』「」《》")


def _similarity(qq, candidate):
    a, b = _key(qq), _key(candidate)
    if not a or not b:
        return 0
    if a == b:
        return 1
    if min(len(a), len(b)) >= 6 and (a in b or b in a):
        return .9
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def _rank(qq, album):
    names = [album["name"], *(album.get("alias") or []), *(album.get("transNames") or [])]
    return max(_similarity(title, name) for title in {qq, _short_title(qq)}
               for name in names if isinstance(name, str))


class Catalogue:
    def __init__(self, client, cache, delay):
        self.client = client
        self.cache = cache
        self.delay = delay
        self.next_call = 0

    def _read(self, route, **params):
        for attempt in range(3):
            time.sleep(max(0, self.next_call - time.monotonic()))
            self.next_call = time.monotonic() + self.delay
            try:
                return self.client.call(route, **params)
            except ServiceError as exc:
                # Pause on throttling or challenges. Only retry transient transport errors.
                if not re.search(r"HTTP (?:5\d\d|None)$", str(exc)) or attempt == 2:
                    raise
                time.sleep(2 ** (attempt + 1))

    def search(self, query):
        path = self.cache / ("search-" + sha256(query.encode()).hexdigest() + ".json")
        if path.exists():
            return load(path)["hits"]
        response = self._read("search/get", s=query, type=10, limit=20, offset=0)
        result = response.get("result") or {}
        hits = result.get("albums")
        if hits is None and result.get("albumCount") == 0:
            hits = []
        if not isinstance(hits, list):
            raise ServiceError("专辑搜索返回格式异常")
        slim = [{k: hit.get(k) for k in ("id", "name", "alias", "transNames", "size")} for hit in hits]
        save(path, {"query": query, "hits": slim})
        return slim

    def detail(self, album_id):
        path = self.cache / f"album-{album_id}.json"
        if path.exists():
            return load(path)
        result = self._read(f"v1/album/{album_id}", id=album_id)
        album = result.get("album") or {}
        songs = result.get("songs") or []
        ids = {song["id"] for song in songs}
        complete = (album.get("id") == album_id and album.get("size") == len(songs) == len(ids))
        data = {"id": album_id, "name": album.get("name"), "declared": album.get("size"),
                "received": len(songs), "complete": complete,
                "songs": [track(song) for song in songs] if complete else []}
        if complete:
            save(path, data)
        return data

    def resolve(self, name):
        hits = {}
        short = _short_title(name)
        queries = [name]
        if len(_key(short)) >= 4 and short != name:
            queries.append(short)
        for query in queries:
            for hit in self.search(query):
                score = _rank(name, hit)
                if score >= .74 and hit.get("id"):
                    hits[hit["id"]] = score
            if hits:
                break
        pool = {}
        reports = []
        for aid in sorted(hits, key=hits.get, reverse=True)[:3]:
            detail = self.detail(aid)
            reports.append({k: v for k, v in detail.items() if k != "songs"})
            for song in detail["songs"]:
                pool[song["id"]] = song
        return list(pool.values()), reports


def build(plan_path, output, delay=.32):
    cache = output.parent / "albums_cache"
    names = Counter(row["source"]["album"] for row in load(plan_path)["rows"]
                    if row["status"] != "matched" and row["source"]["album"].strip())
    albums, report = {}, {}

    def checkpoint():
        save(output, albums)
        save(cache / "report.json", report)
        print(f"{len(albums)}/{len(names)} names, {sum(map(bool, albums.values()))} with tracks, "
              f"{sum(map(len, albums.values()))} candidates", flush=True)

    with closing(Client(False)) as client:
        catalogue = Catalogue(client, cache, delay)
        try:
            for name, count in names.most_common():
                try:
                    songs, details = catalogue.resolve(name)
                except ServiceError as exc:
                    report[name] = {"error": str(exc), "unresolved_tracks": count}
                    if re.search(r"(?:HTTP (?:429|403|5\d\d|None)|service code (?:-462|429|403|301))$", str(exc)):
                        raise
                    continue
                albums[name] = songs
                report[name] = {"details": details, "unresolved_tracks": count}
                if len(albums) % 50 == 0:
                    checkpoint()
        finally:
            checkpoint()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--delay", type=float, default=.32, help="minimum seconds between requests")
    args = parser.parse_args()
    build(args.plan, args.output, max(.25, args.delay))
