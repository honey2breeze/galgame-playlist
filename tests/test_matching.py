"""Synthetic recordings only. No real listening history or network access."""
import unittest

from netease_mcp.matching import match, queries


def song(ident, **changes):
    return {"id": ident, "name": "Paper Stars", "artists": ["Floe Quartet"],
            "album": "Snow and Ink", "duration_ms": 197000, **changes}


class RecordingMatches(unittest.TestCase):
    def test_translation_unicode_and_label(self):
        source = song(1, name="Ｐａｐｅｒ　Ｓｔａｒｓ（纸星）", artists=["日本群星", "Floe Quartet"])
        self.assertEqual(queries(source)[:2], ["Paper Stars Floe Quartet", "Paper Stars"])
        result = match(source, [song(9, artists=["FLOE quartet"], duration_ms=197700)])
        self.assertEqual(result["target_id"], 9)

    def test_homonym_or_different_vocalist_not_enough(self):
        for other in [["Someone Else"], ["Floe Quartet", "Guest"]]:
            with self.subTest(other=other):
                result = match(song(1), [song(2, artists=other)])
                self.assertEqual(result["status"], "review")
                self.assertIsNone(result["target_id"])

    def test_same_length_alternate_versions(self):
        for version in ["Inst.", "OFF VOCAL", "伴奏", "カラオケ", "インスト", "オフボーカル", "Acoustic",
                        "Live", "Cloud Remix", "TV Size", "Short ver.", "2025 ver."]:
            with self.subTest(version=version):
                other = song(2, name=f"Paper Stars ({version})")
                self.assertEqual(match(song(1), [other])["status"], "review")
        self.assertIsNone(match(song(1, name="Paper Stars (Part II)"),
                                [song(2, name="Paper Stars (Part I)")])["target_id"])

    def test_hidden_version_in_display_title(self):
        display = "Paper Stars (纸星) (Inst.)"
        source = song(1, title=display, aliases=[display])
        candidates = [song(2), song(3, name="Paper Stars (Instrumental)")]
        self.assertEqual(match(source, candidates)["target_id"], 3)

    def test_missing_duration_and_duplicate_versions(self):
        self.assertIsNone(match(song(1), [song(3, duration_ms=0)])["target_id"])
        self.assertIsNone(match(song(1), [song(3, duration_ms=87000)])["target_id"])
        self.assertEqual(match(song(1), [song(3), song(4)])["status"], "review")
        self.assertEqual(match(song(1), [song(3), song(3)])["target_id"], 3)

    def test_album_breaks_tie_with_compilation(self):
        result = match(song(1), [song(2, album="Acorn Anthology"), song(3)])
        self.assertEqual(result["target_id"], 3)

    def test_no_fuzzy_auto_intake(self):
        self.assertEqual(match(song(1), [song(9, name="Paper Star")])["status"], "missing")
        self.assertEqual(match(song(1), [])["status"], "missing")

    def test_alias_match_needs_independent_evidence(self):
        alternate = song(5, name="紙の星", aliases=["Paper Stars"])
        self.assertEqual(match(song(1), [alternate])["target_id"], 5)
        self.assertIsNone(match(song(1, album="Other"), [alternate])["target_id"])

    def test_explicit_credit_alias_and_script_variants(self):
        source = song(1, name="樱色的梦", artists=["月岛优"], artist_titles=["月岛优 (つきしま ゆう)"])
        for artist in ["月島優", "つきしまゆう"]:
            with self.subTest(artist=artist):
                candidate = song(2, name="桜色的夢", artists=[artist])
                self.assertEqual(match(source, [candidate])["target_id"], 2)
        other = song(3, name="桜色的夢", artists=["月島美"])
        self.assertIsNone(match(source, [other])["target_id"])

    def test_all_singers_required_in_joined_credit(self):
        for joint in ["星野雪・花鳥夏", "星野雪×花鳥夏"]:
            source = song(1, artists=[joint])
            self.assertEqual(match(source, [song(2, artists=["花鳥夏", "星野雪"])])["target_id"], 2)
            self.assertIsNone(match(source, [song(3, artists=["花鳥夏"])])["target_id"])
        source = song(1, name="Paper Stars (feat. Cloudlet)")
        self.assertEqual(match(source, [song(2, artists=["Floe Quartet", "Cloudlet"])])["target_id"], 2)
        self.assertIsNone(match(source, [song(3)])["target_id"])

    def test_cast_replacement_is_not_an_alias(self):
        source = song(1, artists=["ルリ (CV.花鳥夏)"])
        self.assertEqual(match(source, [song(2, artists=["花鳥夏"])])["target_id"], 2)
        self.assertIsNone(match(source, [song(3, artists=["ルリ (CV.星野雪)"])])["target_id"])

    def test_album_equivalence_without_edition_guessing(self):
        source = song(1, album="雪夜 オリジナル・サウンドトラック")
        single = song(2, album="Paper Stars")
        album = song(3, album="雪夜 Original Soundtracks", duration_ms=199010)
        self.assertEqual(match(source, [single, album])["target_id"], 3)
        same = song(4, album="雪夜 O.S.T")
        self.assertIsNone(match(source, [album, same])["target_id"])
        conflicting = song(5, album="雪夜 Original Soundtrack", artists=["Snow Queen"])
        self.assertIsNone(match(source, [single, conflicting])["target_id"])

    def test_different_game_notes_and_actual_versions(self):
        source = song(1, title="Paper Stars (Full chorus ver.)")
        candidate = song(2, name="Paper Stars -full chorus Ver-", aliases=["ゲーム「ピアノの夜」EDテーマ"])
        self.assertEqual(match(source, [candidate])["target_id"], 2)
        for suffix in ["Remaster", "Cover Floe", "Piano ver.", "試聴版", "Re-recording", "再録"]:
            with self.subTest(suffix=suffix):
                self.assertIsNone(match(source, [song(3, name=f"Paper Stars ({suffix})")])["target_id"])

    def test_label_credit_requires_album_duration_and_specific_title(self):
        source = song(1, artists=["Various Artists"])
        self.assertEqual(match(source, [song(2)])["target_id"], 2)
        self.assertIsNone(match(source, [song(2, duration_ms=199000)])["target_id"])
        self.assertIsNone(match(source, [song(2, album="Paper Stars")])["target_id"])
        self.assertIsNone(match(song(1, name="O", artists=[]), [song(3, name="O")])["target_id"])

    def test_edition_only_marked_on_album_and_close_duration_conflict(self):
        for album in ["Live 2030", "Floe Acoustic", "Cover Songs", "Snow and Ink リマスター"]:
            with self.subTest(album=album):
                self.assertIsNone(match(song(1), [song(2, album=album)])["target_id"])
        first = song(2, album="Anthology", duration_ms=199900)
        second = song(3, album="Outtakes", duration_ms=200300)
        self.assertIsNone(match(song(1), [first, second])["target_id"])

    def test_explicit_catalogue_album_names_resolve_ties(self):
        pairs = [
            ("ゲーム「雪夜」オリジナルサウンドトラックCD", "雪夜 Original Soundtrack"),
            ("雪夜 予約特典 サントラCD", "雪夜 Original Soundtrack"),
            ("雪夜 初回限定版 ボーカルCD", "雪夜 ボーカルCD"),
            ("-Moonbeam- Snowfall Soundtracks", "Snowfall Soundtrack -Moonbeam-"),
            ("Snowfall OST", "Snowfall Original Soundtrack"),
            ("雪夜 オリジナルサウンドトラック「Snow and Ink」", "Snow and Ink"),
            ("TVアニメ「雪夜」エンディングテーマ: Paper Stars", "Paper Stars"),
            ("PS3ソフト「雪夜」守護女神Vol.2", "雪夜 守护女神 Vol. 2"),
        ]
        for full, short in pairs:
            with self.subTest(full=full):
                source = song(1, album=full)
                found = song(2, album=short, duration_ms=197600)
                compilation = song(3, album="Cloudy Songs")
                self.assertEqual(match(source, [compilation, found])["target_id"], 2)
                self.assertIsNone(match(source, [compilation, found, song(4, album=short)])["target_id"])

    def test_never_choose_a_different_volume_or_remake(self):
        for first, second in [
            ("PS3ソフト「雪夜」守護女神Vol.2", "雪夜 守護女神 Vol.3"),
            ("「雪夜」第3巻 特典CD", "雪夜 Vol. 4"),
            ("雪夜 Remastered 2020", "雪夜 Remastered 2022"),
            ("雪夜", "雪夜 リメイク"),
            ("Snowfall", "Snowfall II"),
        ]:
            with self.subTest(first=first, second=second):
                self.assertIsNone(match(song(1, album=first), [song(2, album=second)])["target_id"])

    def test_two_truncated_editions_never_break_a_tie(self):
        source = song(1, album="PS3ソフト「雪夜」Vocal Collection")
        pc = song(2, album="PCゲーム「雪夜」Vocal Collection")
        compilation = song(3, album="Snow Anthology")
        self.assertIsNone(match(source, [pc, compilation])["target_id"])
        subtitle = song(4, album="雪夜 オリジナルサウンドトラック「Snow and Ink」")
        self.assertEqual(match(song(1), [subtitle, song(5)])["target_id"], 5)

    def test_production_credits_require_instrumental_corroboration(self):
        vocal = song(2, artists=["Composer", "Floe Quartet"])
        inst = song(3, name="Paper Stars (Karaoke)", artists=["Composer"])
        self.assertEqual(match(song(1), [vocal, inst])["target_id"], 2)
        self.assertEqual(match(song(1), [vocal, inst, song(4)])["target_id"], 4)
        self.assertIsNone(match(song(1), [vocal])["target_id"])
        for invalid in [
            dict(inst, album="Other album"),
            dict(inst, artists=["Floe Quartet", "Composer"]),
            dict(inst, artists=["Someone Else"]),
            dict(inst, name="Paper Snow (Karaoke)"),
            dict(inst, duration_ms=128000),
        ]:
            with self.subTest(invalid=invalid):
                self.assertIsNone(match(song(1), [vocal, invalid])["target_id"])
        self.assertIsNone(match(song(1), [dict(vocal, duration_ms=199200), inst])["target_id"])
        self.assertIsNone(match(song(1), [dict(vocal, artists=["Composer", "Guest"]), inst])["target_id"])
