"""Conservative recording matching for two music catalogues. No network I/O."""
from __future__ import annotations

import re
import unicodedata


def _text(value):
    return unicodedata.normalize("NFKC", value or "").strip()


def _key(value):
    return "".join(c for c in _text(value).casefold() if c.isalnum())


# Explicit alternative credits, not a general-purpose Chinese/Japanese converter.
_CREDITS = {
    "霜月遥": "霜月はるか", "伊藤加奈子": "いとうかなこ", "桥本美雪": "橋本みゆき",
    "橋本美雪": "橋本みゆき", "佐咲纱花": "佐咲紗花", "榊原由依": "榊原ゆい",
    "川田麻美": "川田まみ", "原田瞳": "原田ひとみ", "水树奈奈": "水樹奈々",
    "水樹奈奈": "水樹奈々", "田村由香里": "田村ゆかり", "米仓千寻": "米倉千尋",
    "冈崎律子": "岡崎律子", "平野绫": "平野綾", "宫崎羽衣": "宮崎羽衣",
    "茅原实里": "茅原実里", "日笠阳子": "日笠陽子", "栗林美奈实": "栗林みな実",
    "ゴードベッド": "GOATBED", "初音未来": "初音ミク",
}
# Only fold common catalogue glyph variants, not the readings of whole titles.
_GLYPHS = str.maketrans({
    "爱": "愛", "纱": "紗", "樱": "桜", "櫻": "桜", "亚": "亜", "凉": "涼",
    "响": "響", "树": "樹", "东": "東", "铃": "鈴", "惠": "恵", "鹤": "鶴",
    "绫": "綾", "达": "達", "仓": "倉", "织": "織", "泽": "沢", "梦": "夢",
    "种": "種", "阳": "陽", "岛": "島", "宫": "宮", "桥": "橋", "绪": "緒",
    "实": "実", "见": "見", "约": "約", "记": "記", "忆": "憶", "诗": "詩",
    "风": "風", "鸟": "鳥", "终": "終", "纯": "純", "愿": "願", "唤": "喚",
    "乐": "楽", "华": "華", "时": "時", "优": "優", "壽": "寿", "亞": "亜",
    "边": "辺", "邊": "辺", "则": "則", "绘": "絵", "车": "車", "姬": "姫",
    "题": "題", "护": "護", "蟲": "虫", "呗": "唄",
})


def _catalogue_key(value):
    return _key(value).translate(_GLYPHS)


# Different script and transliteration of an artist credit. Never infer an
# alias from the fact that singers performed a song with the same title.
_SPELLINGS = {
    _catalogue_key(a): _catalogue_key(b) for a, b in {
        "志方晶子": "志方あきこ", "佐佐木惠梨": "佐々木恵梨", "南条爱乃": "南條愛乃",
        "米泽圆": "米澤円", "铃木木乃美": "鈴木このみ", "上原玲奈": "上原れな",
        "结城爱良": "結城アイラ", "渡邊カズヒロ": "ワタナベカズヒロ", "遥空": "遥そら",
        "大原沙耶香": "大原さやか", "河野万里奈": "河野マリナ", "铃木惠子": "すずきけいこ",
        "后藤麻衣": "後藤麻衣", "田中理理": "田中理々", "桃井晴子": "桃井はるこ",
        "小林优": "小林ゆう", "しほり": "Shihori", "Minami Kuribayashi": "栗林みな実",
        "Haruka Shimotsuki": "霜月はるか", "じまんぐ": "JIMANG",
    }.items()
}
_LABELS = {_catalogue_key(s) for s in (
    "Various Artists", "Various", "VA", "群星", "日本群星", "日本ACG", "オムニバス",
    "网络歌手", "Unknown Artist", "未知歌手", "Key Sounds Label", "Visual Arts", "VISUAL ARTS / Key",
)}
_PAREN = re.compile(r"\(([^()]*)\)|【([^【】]*)】|\[([^\[\]]*)\]")
_FEAT = re.compile(r"^(?:feat(?:uring)?|ft)\.?\s+(.+)$", re.I)
_SUFFIX = re.compile(
    r"(?:\s+|\s*[-~]\s*)(?P<version>(?:off\s*vocal|instrumental|inst\.?|karaoke|"
    r"live|acoustic|remix|伴奏|カラオケ|tv\s*size|(?:short|full|long|game|tv)(?:\s*size)?\s*ver(?:sion)?\.?))[-~]?$",
    re.I,
)
_CV = re.compile(r"\(\s*CV[.:：\s]+\s*([^()]+)\)", re.I)
_FULL_CHORUS = re.compile(
    r"(?:\s*[-~]\s*|\s+|(?<=[^a-z]))full(?:\s*chorus)?\s*ver(?:sion)?\.?[-~]?$", re.I,
)
_EDITION = re.compile(
    r"(?<![a-z])(?:live|cover|acoustic|piano|remix|remake|remaster(?:ed|ing)?)(?![a-z])|"
    r"リマスター|リメイク|新録|再録|重制版|ライブ|アコースティック|カバーアルバム|翻唱|演唱会|现场版|伴奏专辑", re.I,
)
_VOLUME = re.compile(r"(?:vol(?:ume)?\.?\s*|disc\s*)(\d+|[ivx]+)(?![a-z0-9])|第?(\d+)巻", re.I)
_THEME = re.compile(
    r"^(?P<name>.+?)\s*[~〜<]\s*.+?\s+(?:(?:OP|ED)\d*(?:テーマ|主題歌)|"
    r"(?:Opening|Ending) Theme|(?:オープニング|エンディング)テーマ)[~〜>]?$", re.I,
)
_ALBUM_NOTE = re.compile(
    r"\s*\((?:ゲーム|アニメ|PCゲーム|TVアニメ|游戏|动画).+"
    r"(?:テーマ|ソング|主題歌|片头曲|片尾曲|主题曲|OP|ED)\)$", re.I,
)
_GAME_PREFIX = re.compile(r"^(?:(?:PC(?:用)?)?ゲーム|(?:TV)?アニメ|PS[2345]ソフト)(?=[「『“])", re.I)
_BONUS = re.compile(
    r"(?:初回限定版|初回特典|予約特典|同梱特典)\s*(?=(?:オリジナル|original\s*)?"
    r"(?:サウンドトラック|サントラ|sound\s*track|ボーカルCD))", re.I,
)
_QUOTED_ALBUM = re.compile(
    r"^(.+?)(?:オリジナルサウンドトラック|キャラクターソング|works\s+best\s+album|"
    r"(?:OP|ED|オープニング|エンディング)?(?:主題歌|テーマ(?:ソング)?)(?:マキシシングル)?)"
    r"[:\s]*[『「“\"]([^』」”\"]{3,})[』」”\"]$", re.I,
)
_EDITION_PREFIX = re.compile(
    r"\d|(?:vol|disc|part|edition|version)\b|巻|版|初回|限定|特典|再録|復刻|リメイク", re.I,
)


def _artist(value):
    name = _text(value).split("(")[0].strip()
    return _CREDITS.get(name, name)


def _items(value):
    return [value] if isinstance(value, str) else value or []


def _credit(value):
    name = _catalogue_key(_artist(value))
    return _SPELLINGS.get(name, name)


def _singer_groups(row, featured):
    """One set per credited singer, including only explicit alternate names."""
    artists = _items(row.get("artists"))
    display = _items(row.get("artist_titles"))
    groups = []
    has_label = any(_key(a) in {"visualarts", "keysoundslabel", "visualartskey"} for a in artists)
    for i, artist in enumerate([*artists, *featured]):
        key = _credit(artist)
        if not key or key in _LABELS or (has_label and key == "key"):
            continue
        # Joined and split artist lists must account for every singer.
        parts = re.split(r"[×・、,]", _artist(artist))
        if len(set(parts)) > 1 and all(len(_key(p)) >= 2 for p in parts):
            groups.extend(frozenset([_credit(p)]) for p in parts)
            continue
        values = {key}
        for text in [artist, display[i] if i < len(artists) and i < len(display) else ""]:
            if _credit(text) != key:
                continue
            cv = _CV.search(_text(text))
            if cv:
                # The same role can be voiced by different performers.
                values = {_credit(cv[1])}
                break
            if text != artist or re.fullmatch(r"[가-힣]+\s*\([a-zA-Z]+\)", _text(text)):
                for alt in re.findall(r"\(([^()]+)\)", _text(text)):
                    values.update(_credit(v) for v in alt.split("|") if len(_key(v)) >= 2)
        group = frozenset(values - _LABELS - {""})
        if group and not any(group.intersection(g) for g in groups):
            groups.append(group)
    return groups


def _same_singers(left, right):
    if not left or not right:
        return False
    if len(left) == len(right):
        # Require unambiguous one-to-one matches, even for a long cast list.
        return all(sum(bool(a & b) for b in other) == 1
                   for own, other in ((left, right), (right, left)) for a in own)
    return False


def _album_key(value):
    value = _ALBUM_NOTE.sub("", _text(value))
    value = re.sub(r"\s+[-~]\s*EP$", "", value, flags=re.I)
    value = re.sub(r"\bO\.?S\.?T\.?$", "Original Soundtrack", value, flags=re.I)
    key = _catalogue_key(value)
    key = re.sub(r"(soundtrack|サウンドトラック)(?:s|ス)?(?:cd)?$", r"\1", key)
    return re.sub(r"オリジナルサウンドト?ラック$|サントラ(?:cd)?$", "originalsoundtrack", key)


def _album_aliases(value, singers):
    """Only compare an abbreviation with a *complete* title on the other side.

    Never equate two truncated releases, such as a PC bonus and a PS3 bonus
    which happen to share a game title. Keep all volume and edition numbers.
    """
    value = _text(value).replace("约", "約").replace("题", "題")
    title = _BONUS.sub("", _GAME_PREFIX.sub("", value)).strip()
    variants = {title}
    credited = re.match(r"^([^/\s]+)[/\s]+(.+)$", title)
    if credited and any(_credit(credited[1]) in group for group in singers):
        variants.add(credited[2])
    # Some releases print the soundtrack subtitle first in one catalogue.
    leading = re.fullmatch(r"-([^-]+)-\s*(.+sound\s*tracks?)", title, re.I)
    if leading:
        variants.add(_album_key(leading[2]) + leading[1])
    quoted = _QUOTED_ALBUM.fullmatch(title)
    if quoted and not _EDITION_PREFIX.search(quoted[1]):
        variants.add(quoted[2])
        variants.add(quoted[1] + quoted[2])
        if "オリジナルサウンドトラック" in title and not _EDITION_PREFIX.search(quoted[2]):
            variants.add(quoted[1] + " Original Soundtrack")
    # Titles of OP/ED singles are sometimes printed after a colon.
    single = re.fullmatch(r"(.+?)(?:オープニング|エンディング)(?:テーマ|主題歌):\s*(.+)", title)
    if single and not _EDITION_PREFIX.search(single[1]):
        variants.add(single[2])
    # Bracketed Chinese translation between a game and the release type.
    bilingual = re.fullmatch(r"(.+?)\[[一-龯]{3,}\]\s*(オリジナル(?:マキシシングル|サウンドトラック).*)", title)
    if bilingual and not _EDITION_PREFIX.search(title):
        variants.add(bilingual[1] + bilingual[2])
    return {key for v in variants if len(key := _album_key(v)) >= 4}


def _different_volumes(source, target):
    a, b = _text(source), _text(target)
    left, right = _VOLUME.search(a), _VOLUME.search(b)
    if left and right:
        return (left[1] or left[2]).casefold() != (right[1] or right[2]).casefold()
    for full, other in ((a, b), (b, a)):
        # A trailing Roman series number is part of the release name.
        base = re.fullmatch(r"(.+?)\s+[IVX]{1,5}", full)
        if base and _album_key(base[1]) == _album_key(other):
            return True
    return False


def _production_only(left, right, backing):
    """Verify a strict credit subset without ever accepting a different singer."""
    if not left or not right or len(left) == len(right):
        return False
    short, long = sorted((left, right), key=len)
    common = [a for a in long if any(a & b for b in short)]
    if not _same_singers(common, short):
        return False
    extras = [a for a in long if a not in common]
    # A same-album instrumental can identify production credits. Never infer
    # roles when that edition also credits the singer, as many services do.
    for credits in backing:
        if not any(a & b for a in short for b in credits) and all(
                any(a & b for b in credits) for a in extras):
            return True
    return False


def _strip_title(name):
    """Remove parenthesised search noise, retaining the complete name for scoring."""
    clean = _PAREN.sub(lambda m: " " if m.start() else m.group(), _text(name))
    return " ".join(_SUFFIX.sub("", clean.strip()).split()) or _text(name)


def queries(source: dict) -> list[str]:
    """Search with the artist first, then relax the query when needed."""
    base = _strip_title(source.get("name"))
    if not base:
        return []
    names = (_artist(a) for a in _items(source.get("artists")))
    artist = next((a for a in names if a and _key(a) not in _LABELS), "")
    options = [f"{base} {artist}".strip(), base]
    for alt in _items(source.get("aliases")):
        short = _strip_title(alt)
        if short and _key(short) != _key(base) and len(short) <= 48:
            options.append(f"{short} {artist}".strip())
            break
    return list(dict.fromkeys(options))


def _version(label):
    """Recording differences must survive punctuation/translation removal."""
    suffix = re.search(r"(?:(?<![a-z])|(?<=full)|(?<=tv))ver(?:sion)?\.?$", label, flags=re.I)
    key = _key(label[:suffix.start()] if suffix else label)
    if key in {"inst", "instrumental", "offvocal", "karaoke", "カラオケ", "カラオケバージョン",
               "インスト", "インストゥルメンタル", "オフボーカル", "オフヴォーカル", "伴奏", "纯音乐"}:
        return "instrumental"
    if key in {"short", "shortsize", "ショート", "短版"}:
        return "short"
    if key in {"tv", "tvsize", "tvサイズ", "tvアニメ", "tvanime", "tvanimation"}:
        return "tv"
    if key in {"gameedit", "gameedition"}:
        return "gameedit"
    if key in {"full", "fullsize", "fullchorus", "long", "フル", "完整版", "single",
               "original", "opfull", "edfull"}:
        return ""
    if re.search(r"live|remix|acoustic|mix|cover|piano|arrang|edit|solo|duet|"
                 r"instrumental|offvocal|karaoke|voiceless|orchest|medley|spedup|slowed|"
                 r"カラオケ|インスト|オフ[ボヴ]ォ?ーカル|オルゴール|アレンジ|ピアノ|アコースティック|ライブ|"
                 r"翻唱|伴奏|现场|纯音|钢琴|合唱|独唱|劇場版サイズ|ゲームサイズ|"
                 r"newrecording|newtake|rerecord|remaster|リマスター|再録|重新录制|重录|试听版|試聴版", key):
        return key
    if key in {"gamesize", "game", "ゲーム", "demo", "inst", "bgm"}:
        return key
    if suffix:
        return key
    if re.fullmatch(r"(?:part|vol|track|第)?(?:\d+|[ivx]+)(?:章|部|幕)?", key):
        return key
    return ""


def _metadata(row):
    name = _text(row.get("name"))
    aliases = [_text(x) for x in _items(row.get("aliases"))]
    featured = []
    versions = set()
    # QQ often stores the version only in the display title. A translation
    # ending with a different release name must not erase that distinction.
    for value in [name, _text(row.get("title")), *aliases]:
        labels = [m.group(1) or m.group(2) or m.group(3) or "" for m in _PAREN.finditer(value)]
        suffix = _SUFFIX.search(value)
        if suffix:
            labels.append(suffix["version"])
        if value in aliases and value != name and not labels and not suffix:
            labels.append(value)
        for label in labels:
            if _ALBUM_NOTE.fullmatch(f"({label})"):
                continue
            feature = _FEAT.match(label)
            if feature:
                featured.append(feature[1])
            elif version := _version(label):
                versions.add(version)
    theme = _THEME.fullmatch(name)
    base = _catalogue_key(_strip_title(_FULL_CHORUS.sub("", theme["name"] if theme else name)))
    names = {base, _catalogue_key(name)}
    for alt in aliases:
        names.add(_catalogue_key(_strip_title(alt)))
    # Some catalogues mark a live or cover edition only on the album.
    album = _text(row.get("album"))
    for edition in _EDITION.findall(album):
        versions.add("album:" + _key(edition))
        versions.update("year:" + year for year in re.findall(r"(?:19|20)\d{2}", album))
    return (base, names - {""}, _singer_groups(row, featured), _album_key(row.get("album")), versions)


def _evaluate(src, dst, source_ms, target_ms):
    base, titles, singers, album, versions = src
    name, alternatives, artists, release, tags = dst
    if not base or not name or not titles.intersection(alternatives):
        return None
    gap = abs(source_ms - target_ms) if (source_ms or 0) > 0 and (target_ms or 0) > 0 else None
    same_album = bool(album and album == release)
    same_artists = _same_singers(singers, artists)
    same_title = base == name
    score = 0.40 if same_title else 0.31
    if same_artists:
        score += 0.30
    elif any(a & b for a in singers for b in artists):
        score += 0.16
    if same_album:
        score += 0.11
    if gap is not None and gap <= 4500:
        score += 0.19 if gap <= 1500 else 0.14
    reason = ""
    if versions != tags:
        reason = "版本标注不一致"
    elif gap is None or gap > (4500 if same_album else 3000):
        reason = "缺少时长或时长差距过大"
    elif not same_title and not (same_album and same_artists and gap <= 1500):
        reason = "仅别名吻合，缺少专辑或歌手佐证"
    elif not same_artists:
        # Some releases list only a label or a collective on one service.
        # Never override two conflicting singer credits using the album alone.
        if singers and artists:
            reason = "歌手署名不同"
        elif not (same_title and same_album and gap <= 1200 and len(base) >= 3):
            reason = "歌手署名不完整"
        else:
            score = 0.80
    if reason:
        return False, round(score * 0.65, 3), reason
    return True, round(score, 3), (
        "曲名、专辑和时长一致，部分署名为厂牌或合辑" if not same_artists
        else "曲名、歌手、专辑和时长吻合" if same_album
        else "曲名、歌手和时长吻合"
    )


def match(source: dict, candidates: list[dict]) -> dict:
    """Return a decision for one source row. Only 'matched' supplies a target ID.

    Caller must also detect collisions across source rows prior to writing.
    Scores are ranking weights in [0,1], not probabilities.
    """
    src = _metadata(source)
    title, _, singers, album, versions = src
    source_ms = source.get("duration_ms")
    ranked = {}
    same_album = set()
    conflicting_credit = False
    gaps = {}
    direct = set()
    aliases = _album_aliases(source.get("album"), singers)
    pool = [(row, _metadata(row)) for row in candidates if row.get("id")]
    backing = [artists for row, (name, _, artists, release, tags) in pool
               if title == name and release == album and tags == versions | {"instrumental"}
               and source_ms and row.get("duration_ms") and abs(source_ms - row["duration_ms"]) <= 3000]
    for row, dst in pool:
        ident = row["id"]
        name, _, artists, release, tags = dst
        target_ms = row.get("duration_ms")
        assessment = _evaluate(src, dst, source_ms, target_ms)
        if (assessment and title == name and album and release and versions == tags
                and source_ms and target_ms):
            gap = abs(source_ms - target_ms)
            if album == release and assessment[0] and _same_singers(singers, artists):
                direct.add(ident)
            elif album != release and _different_volumes(source["album"], row["album"]):
                assessment = False, 0.55, "专辑卷次不同"
            elif (album == release and gap <= 1200 and "instrumental" not in versions
                    and _production_only(singers, artists, backing)):
                assessment = True, 0.96, "同专辑、曲名和时长吻合，附加署名与同曲伴奏一致"
            elif (assessment[0] and album != release and gap <= 1800
                  and (release in aliases or album in _album_aliases(row.get("album"), artists))):
                assessment = True, 0.96, "曲名、歌手和时长吻合，专辑名有对应简写"
        if assessment and (ident not in ranked or assessment > ranked[ident]):
            ranked[ident] = assessment
            if album and album == release:
                same_album.add(ident)
                if assessment[2] == "歌手署名不同" and name == title:
                    conflicting_credit = True
            elif (name == title and versions == tags and source_ms and target_ms
                  and _same_singers(singers, artists)):
                gaps[ident] = abs(source_ms - target_ms)
    if not ranked:
        return {"status": "missing", "target_id": None, "score": 0.0,
                "reason": "未找到曲名或别名一致的候选", "candidate_ids": []}
    ordered = sorted(ranked, key=lambda i: (i in direct, *ranked[i][:2]), reverse=True)
    best = ordered[0]
    accepted, score, reason = ranked[best]
    if accepted and best not in same_album and conflicting_credit:
        accepted, reason = False, "同专辑录音的歌手署名存在冲突"
    if accepted and best in gaps and any(3000 < gap <= gaps[best] + 1500 for gap in gaps.values()):
        # A near-tie just outside the duration cutoff cannot prove an edition.
        accepted, reason = False, "非同专辑的多条录音时长接近，无法确认版本"
    if accepted and len(ordered) > 1:
        other, confidence, _ = ranked[ordered[1]]
        # A unique album match outweighs sub-three-second encoder differences.
        # Equally supported editions stay pending, even for identical timings.
        if other and (ordered[1] in direct or not direct) and score - confidence < 0.055:
            accepted, reason = False, "多条录音相近，无法唯一确认版本"
    return {"status": "matched" if accepted else "review", "target_id": best if accepted else None,
            "score": score, "reason": reason, "candidate_ids": ordered[:5]}
