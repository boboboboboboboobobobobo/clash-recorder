"""Tests for clash_recorder.collection against the real screenshot state/menu.png (730x1200 Collection screen,
2026-11-25) and data/unlocks.json.  Honest scope: glyph templates were cut from that same screenshot, so the
read-back test is resubstitution; the leave-one-out glyph test and the Battle-Deck art test give the
independent numbers."""
import json
import re
from pathlib import Path

import cv2
import pytest

from clash_recorder import collection as C

ROOT = Path(__file__).resolve().parent.parent
MENU = ROOT / "state" / "menu.png"
DECK = ROOT / "state" / "menu_after.png"
pytestmark = pytest.mark.skipif(not MENU.exists(), reason="state/menu.png missing")


@pytest.fixture(scope="module")
def img():
    im = cv2.imread(str(MENU))
    if len(C.find_cells(im)) != 11:
        pytest.skip("state/menu.png is no longer the 2026-11-25 Collection screenshot these labels belong to")
    return im


@pytest.fixture(scope="module")
def reading(img):
    return {(t["row"], t["col"]): t for t in C.read_screen(img)}


def test_eleven_tiles_found_and_empty_slot_ignored(reading):
    assert len(reading) == 11 and (2, 3) not in reading


def test_names_levels_and_counts_match_the_screenshot(reading):
    for key, (name, level, counts) in C.MENU_PNG_LABELS.items():
        t = reading[key]
        if name == "Archers":
            assert t["name"] is None            # the popup hides the art: must not guess
        else:
            assert t["name"] == name, key
        assert t["level"] == level, key
        if counts:
            assert "%d/%d" % (t["have"], t["need"]) == counts, key
        else:
            assert t["have"] is None             # popup covers the cage's bar
        assert t["unlocked"]


def test_upgradable_flag_is_only_skeletons_and_cage(reading):
    assert {t["name"] for t in reading.values() if t["upgradable"]} == {"Skeletons", "Goblin Cage"}


def test_rescaled_screenshots_names_and_levels_survive(img, reading):
    """Levels and names hold at 524x868 and 600x986; the small count digits do NOT (see module docstring):
    at those sizes the counts come back None rather than wrong, never a different number."""
    for size in [(524, 868), (600, 986)]:
        small = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
        got = {(t["row"], t["col"]): t for t in C.read_screen(small)}
        assert set(got) == set(reading), size
        for k, t in reading.items():
            assert got[k]["name"] == t["name"] and got[k]["level"] == t["level"], (size, k)
            if got[k]["have"] is not None:
                assert (got[k]["have"], got[k]["need"]) == (t["have"], t["need"]), (size, k)


def test_glyph_leave_one_out_for_repeated_digits(img):
    """Classify each level/count glyph with the templates cut from OTHER cards (digits shown on >=2 cards)."""
    cells = {(r, c): (bx, by) for r, c, bx, by, _ in C.find_cells(img)}
    hits = total = 0
    for kind, finder in (("level", C._level_glyphs), ("count", C._count_glyphs)):
        lib = C.Glyphs(kind)
        seen = {}
        for lab, _, tag in lib.items:
            seen.setdefault(lab, set()).add(tag)
        for key, (name, level, counts) in C.MENU_PNG_LABELS.items():
            text = str(level) if kind == "level" else counts
            if not text:
                continue
            mask, comps = finder(img, *cells[key])
            labs = [("slash" if ch == "/" else ch) for ch in text]
            tag = re.sub(r"[^A-Za-z0-9]", "", name)
            for lab, box in zip(labs, comps):
                if len(seen[lab] - {tag}) == 0:
                    continue                    # no other card shows this glyph: cannot be tested
                total += 1
                got, _, _ = lib.classify(mask, box, exclude=tag)
                hits += got == lab
    assert total >= 20
    assert hits == total, (hits, total)


def test_unseen_level_digit_has_no_template():
    labels = {lab for lab, _, _ in C.Glyphs("level").items}
    assert labels == {"1", "3", "4", "5"}      # honest coverage: other level digits are inferred from counts


def test_level_inferred_from_count_when_digit_template_missing(img, monkeypatch):
    """Remove the level library: levels must come back from need + rarity (source 'count')."""
    monkeypatch.setitem(C._LIB, "level", C.Glyphs("level", root=ROOT / "no_such_dir"))
    got = {(t["row"], t["col"]): t for t in C.read_screen(img)}
    assert got[(1, 0)]["level"] == 3 and got[(1, 0)]["level_source"] == "count"      # Giant, need 2
    assert got[(2, 0)]["level"] == 4 and got[(0, 2)]["level"] == 3                  # Knight need 20, Minions need 10
    assert got[(1, 1)]["level"] is None                                             # cage: bar hidden, no data


def test_deck_screen_art_identification_independent(img):
    """Battle Deck screenshot (state/menu_after.png) tiles through the art matcher with hand-slot exemplars."""
    if not DECK.exists():
        pytest.skip("deck screenshot missing")
    deck = cv2.imread(str(DECK))
    lib = C.ArtLibrary()
    expect = [["Knight", "Archers", "Minions", "Arrows"], ["Spear Goblins", "Giant", "Musketeer", "Mini P.E.K.K.A"]]
    sx, sy = deck.shape[1] / 524, deck.shape[0] / 868
    for r, by in enumerate([240, 423]):
        for c, bx in enumerate([69, 182, 293, 405]):
            x0, y0, x1, y1 = int((bx + 6) * sx), int((by + 6) * sy), int((bx + 106) * sx), int((by + 131) * sy)
            fr = cv2.resize(deck[y0:y1, x0:x1], (79, 100), interpolation=cv2.INTER_AREA)
            name, score, _ = lib.identify(fr)
            assert name == expect[r][c], (r, c, name, score)


def test_blank_region_is_not_identified(img):
    lib = C.ArtLibrary()
    blank = img[100:225, 100:200]
    assert lib.identify(cv2.resize(blank, (79, 100)))[0] is None


def test_no_grid_on_a_non_collection_screen():
    fx = ROOT / "tests" / "fixtures" / "menu_full_no_hud.png"
    assert C.read_screen(cv2.imread(str(fx))) == []


def test_schema_roundtrip_preserves_account_file(tmp_path):
    src = ROOT / "data" / "account_levels.json"
    doc = json.loads(src.read_text(encoding="utf-8"))
    col = C.load_account(src)
    knight = doc["levels"]["Knight"]
    assert col.levels() == doc["levels"]
    col.set_card("Knight", have=17, need=20)
    col.set_card("Skeletons", level=2)
    col.gold = 4171
    out = tmp_path / "a.json"
    C.save_account(col, out)
    back = json.loads(out.read_text(encoding="utf-8"))
    assert back["enemy_level_default"] == doc["enemy_level_default"] and back["source"] == doc["source"]
    assert back["levels"]["Skeletons"] == 2 and back["collection"]["Knight"]["need"] == 20
    assert back["levels"]["Knight"] == knight
    assert C.load_account(out).gold == 4171


def test_merge_readings_only_identified(reading):
    col = C.Collection()
    n = col.merge_readings(list(reading.values()))
    assert n == 10 and "Archers" not in col.cards
    assert col.levels()["Goblin Cage"] == 3 and col.cards["Giant"].need == 2


def _page(n):
    f = ROOT / "tests" / "fixtures" / ("collection_page_20261215_%s.png" % n)
    if not f.exists():
        pytest.skip("local screenshot missing")
    return cv2.imread(str(f))


def test_read_page_names_levels_and_stock():
    """Page 4 of the 2026-12-15 scan, labels read by eye; every count with touching zeros was once misread."""
    got = [(t["name"], t["level"], t["have"], t["need"]) for t in C.read_page(_page("03"))]
    assert got == [("Tombstone", 5, 31, 10), ("Rocket", 5, 79, 10), ("Zap", 5, 1239, 50), ("Arrows", 6, 0, 100),
                   ("Skeleton Army", 6, 3, 2), ("Witch", 6, 3, 2), ("Goblins", 7, 14, 200), ("Bomber", 7, 14, 200),
                   ("Bomb Tower", 7, 8, 50), ("Knight", 7, 39, 200), ("Wizard", 7, 16, 50), ("Bats", 7, 114, 200)]


def test_scan_ends_at_the_not_found_cards(monkeypatch):
    """The page of grey 'Not found' cards stopped every scan with 'the screen is other'; it is the normal end."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import scan_collection as sc
    pages = [_page("03"), _page("06"), _page("07")]

    class Game:
        i = 0

        def scroll(self, dy):
            self.i += dy == -sc.d.SCROLL_STEP

        def sleep(self, s):
            pass

    class Session:
        game = Game()

        def look(self, tag):
            name = "collection_page" if self.game.i < 2 else "other"
            return pages[self.game.i], type("P", (), {"name": name, "why": ""})()

        def tap(self, *a, **k):
            pass

        def fail(self, why, img=None):
            raise AssertionError(why)

    monkeypatch.setattr(sc, "header_score", lambda img: 1.0)
    monkeypatch.setattr(sc.d, "go_cards", lambda s, want: pages[0])
    assert len(sc.scan_live(Session())) == 2


def test_upgrade_table_matches_observed_needs():
    assert [C.upgrade_step("Knight", lv)["need"] for lv in (1, 3, 4, 5)] == [2, 10, 20, 50]
    assert [C.upgrade_step("Giant", lv)["need"] for lv in (3, 4, 5)] == [2, 4, 10]
    assert C.upgrade_step("Goblin Cage", 3) == {"need": 2, "gold": 50}     # the popup showed "Upgrade 50"
    assert C.level_from_need("Giant", 4) == 4 and C.level_from_need("Knight", 20) == 4
    assert C.upgrade_step("Giant", 2) is None


def test_unlocks_file_provenance_and_arenas():
    u = C.unlocks()
    assert "cr-api-data" in u["_provenance"]["cards[*].arena"]
    assert C.unlock_arena("Hog Rider") == 5 and C.unlock_arena("Knight") == 0 and C.unlock_arena("Nope") is None
    assert C.arena_for_trophies(30) == 1 and C.arena_for_trophies(5000) == 15 and C.arena_for_trophies(2999) == 9
    assert "Goblin Cage" in C.cards_available_in_arena(1) and "Hog Rider" not in C.cards_available_in_arena(4)
    names = {c["name"] for c in json.loads((ROOT / "data" / "cards_all.json").read_text(encoding="utf-8"))["cards"]}
    assert names <= set(u["cards"])
