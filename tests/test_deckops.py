"""Tests for clash_recorder/deckops.py on saved frames (data/screens_deck/, copies of the user's own screenshots) and
with a fake game backend.  Nothing here touches the real window."""
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clash_recorder import deckops as d  # noqa: E402

SD = ROOT / "data" / "screens_deck"
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DECK_NOW = ["Knight", "Archers", "Minions", "Arrows", "Spear Goblins", "Giant", "Musketeer", "Mini P.E.K.K.A"]


def img(name: str) -> np.ndarray:
    im = cv2.imread(str(SD / name))
    assert im is not None, name
    return im


# --------------------------------------------------------------------------------------------- lock


def test_lock_is_exclusive_and_released(tmp_path):
    p = tmp_path / "game_lock"
    d.acquire_lock("a", p)
    assert json.loads(p.read_text())["owner"] == "a"
    with pytest.raises(d.LockBusy):
        d.acquire_lock("b", p)
    d.release_lock(p)
    assert not p.exists()
    d.acquire_lock("b", p)


def test_lock_stale_after_ten_minutes_is_taken_over(tmp_path):
    p = tmp_path / "game_lock"
    d.acquire_lock("old", p)
    old = time.time() - 601
    os.utime(p, (old, old))
    d.acquire_lock("new", p)
    assert json.loads(p.read_text())["owner"] == "new"
    # a fresh one is not stale
    with pytest.raises(d.LockBusy):
        d.acquire_lock("third", p)


def test_lock_context_manager_removes_file_even_on_error(tmp_path):
    p = tmp_path / "game_lock"
    with pytest.raises(ValueError):
        with d.GameLock("x", p):
            assert p.exists()
            raise ValueError("boom")
    assert not p.exists()


def test_release_does_not_remove_another_processs_lock(tmp_path):
    p = tmp_path / "game_lock"
    p.write_text(json.dumps({"owner": "other", "pid": os.getpid() + 12345, "since": 0}))
    d.release_lock(p)
    assert p.exists()


def test_match_gate(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "recorder_alive", lambda: True)
    p = tmp_path / "latest.json"
    now = 1000.0
    assert d.match_gate(p, now)[0] is True                       # no file: screen check decides
    p.write_text(json.dumps({"status": "ok", "in_match": True, "wall": now}))
    ok, why = d.match_gate(p, now)
    assert not ok and "in_match" in why
    p.write_text(json.dumps({"status": "occluded", "in_match": True, "wall": now - 500}))
    assert d.match_gate(p, now)[0] is False                      # in_match wins even when occluded or stale (up to 10 min)
    monkeypatch.setattr(d, "recorder_alive", lambda: False)
    assert d.match_gate(p, now)[0] is True                       # the recorder was stopped mid-match: its leftover does not block
    p.write_text(json.dumps({"status": "ok", "in_match": True, "wall": now - 5}))
    assert d.match_gate(p, now)[0] is False                      # a fresh in_match always blocks
    monkeypatch.setattr(d, "recorder_alive", lambda: True)
    p.write_text(json.dumps({"status": "occluded", "in_match": True, "wall": now - 4000}))
    assert d.match_gate(p, now)[0] is True                       # a stopped recorder's leftover: the screen check decides
    p.write_text(json.dumps({"status": "ok", "in_match": False, "wall": now}))
    assert d.match_gate(p, now)[0] is True
    p.write_text("not json")
    assert d.match_gate(p, now)[0] is True


# --------------------------------------------------------------------------------------- page reading


def test_classify_decks_page_and_scaled_copy():
    for name in ("decks_page.png", "decks_page_730x1200_resized.png"):
        pg = d.classify_page(img(name), CFG)
        assert pg.name == "deck_page", (name, pg)


def test_classify_card_popup_finds_use_button():
    pg = d.classify_page(img("collection_popup_goblin_cage.png"), CFG)
    assert pg.name == "card_popup"
    x, y, w, h = pg.details["use"]
    assert abs(x - 181) <= 3 and abs(y - 600) <= 3 and 100 <= w <= 115


def test_classify_other_screens_are_not_menu_pages():
    for f, want in (("home_menu_full.png", "home"), ("battle_hud.png", "busy"), ("reward_gold.png", "busy"),
                    ("vs_page.png", "busy")):
        im = cv2.imread(str(ROOT / "data" / "screens" / f))
        assert d.classify_page(im, CFG).name == want, f
    blank = np.zeros((868, 524, 3), np.uint8)
    assert d.classify_page(blank, CFG).name == "other"


def test_read_deck_matches_the_users_battle_deck():
    got = d.read_deck(img("decks_page.png"))
    assert [n for n, _ in got] == DECK_NOW
    assert all(s >= d.MIN_DECK_SCORE for _, s in got)
    got2 = d.read_deck(img("decks_page_730x1200_resized.png"))
    assert [n for n, _ in got2] == DECK_NOW


def test_slot_centres_are_on_the_cards():
    im = img("live_decks_page.png")
    pts = [d.slot_centre(im, k) for k in range(8)]
    assert pts[0] == pytest.approx((73, 311), abs=4) and pts[7] == pytest.approx((453, 486), abs=6)
    assert [p[0] for p in pts[:4]] == sorted(p[0] for p in pts[:4]) and pts[4][1] > pts[0][1]
    assert d.read_deck(img("live_decks_page_0.png"))[1][0] == "Archers"   # Archers' hair touches its badge: still found


def test_grid_layout_scales_from_badges():
    sx, sy = d.grid_scale(d.find_badges(d.to_ref(img("live_decks_page.png"))), d.DECK_ROW_PITCH)
    assert sx == pytest.approx(1.128, abs=0.02) and sy == pytest.approx(0.957, abs=0.02)
    sx, sy = d.grid_scale(d.find_badges(d.to_ref(img("decks_page.png"))), d.DECK_ROW_PITCH)
    assert sx == pytest.approx(1.0, abs=0.02) and sy == pytest.approx(1.0, abs=0.02)
    sx, sy = d.grid_scale(d.find_badges(d.to_ref(img("live_collection_top.png"))))
    assert sx == pytest.approx(1.128, abs=0.02) and sy == pytest.approx(0.959, abs=0.02)


def test_read_collection_finds_cards_with_popup_open():
    tiles = d.read_collection(img("collection_popup_goblin_cage.png"))
    names = {t["name"] for t in tiles}
    # tiles under the popup (Musketeer, Archers, Mini P.E.K.K.A) have no visible badge and are skipped
    assert {"Arrows", "Skeletons", "Minions", "Fireball", "Giant", "Goblin Cage", "Spear Goblins", "Knight"} <= names
    cx, cy = d.find_card(img("collection_popup_goblin_cage.png"), "Skeletons")
    assert abs(cx - 233) <= 6 and abs(cy - 267) <= 8          # menu.py CELL_X[1], CELL_Y[0]
    assert d.find_card(img("collection_popup_goblin_cage.png"), "Valkyrie") is None


# --------------------------------------------------------------------------------------- upgrade button


def test_upgrade_button_gold_with_coin_and_price():
    im = img("collection_popup_goblin_cage.png")
    b = d.read_upgrade_button(im)
    assert b.state == "gold" and b.digits == 2
    assert b.price == 50                       # glyph templates 5 and 0 were learned from this very frame (see digits/)


def test_upgrade_button_live_goblin_hut_popup():
    b = d.read_upgrade_button(img("live_popup_goblin_hut_upgrade.png"))
    assert b.state == "gold" and b.price == 50 and b.digits == 2


def test_popup_without_upgrade_has_no_button():
    for f in ("live_popup_minions.png", "live_popup_spear_goblins.png"):
        b = d.read_upgrade_button(img(f))
        assert b.state == "none", f


def test_upgrade_button_without_coin_is_refused():
    for f in ("collection_popup_goblin_cage.png", "live_popup_goblin_hut_upgrade.png"):
        im = d.to_ref(img(f)).copy()
        use = d.find_use_button(im)
        x, y, w, h = d.find_upgrade_button(im, use)
        roi = im[y:y + h, x + w // 2:x + w]
        coin = cv2.inRange(cv2.cvtColor(roi, cv2.COLOR_BGR2HSV), *d.COIN_HSV) > 0
        roi[coin] = (60, 190, 60)              # paint the coin pixels green: a gem-like / coinless button
        b = d.read_upgrade_button(im, use)
        assert b.state == "gem_or_unknown", f


def test_upgrade_button_grey_and_missing():
    im = d.to_ref(img("collection_popup_goblin_cage.png")).copy()
    use = d.find_use_button(im)
    x, y, w, h = d.find_upgrade_button(im, use)
    im[y:y + h, x:x + w] = (120, 120, 120)
    assert d.read_upgrade_button(im, use).state == "none"        # no green button there any more: never tapped
    assert d.read_upgrade_button(np.zeros((868, 524, 3), np.uint8)).state == "none"


def test_taps_for_popup_buttons():
    im = img("collection_popup_goblin_cage.png")
    use = d.find_use_button(im)
    assert d.use_tap(use) == (235.0, 622.5)
    ux, uy = d.upgrade_tap(im, use)
    assert 541 <= uy <= 590 and 181 <= ux <= 289


# ----------------------------------------------------------------------------------------- swap plan


def test_plan_swaps_for_the_proposal_is_knight_minions_out():
    target = ["Archers", "Arrows", "Giant", "Goblin Cage", "Mini P.E.K.K.A", "Musketeer", "Skeletons", "Spear Goblins"]
    # (notes/deck_proposal.json is now written by the deck brain, so its content changes; the swap planning is what is tested)
    plan = d.plan_swaps(DECK_NOW, target)
    assert plan == [(0, "Knight", "Goblin Cage"), (2, "Minions", "Skeletons")]


def test_plan_swaps_identity_and_errors():
    assert d.plan_swaps(DECK_NOW, list(reversed(DECK_NOW))) == []
    with pytest.raises(ValueError):
        d.plan_swaps(DECK_NOW, DECK_NOW[:7])
    with pytest.raises(ValueError):
        d.plan_swaps(DECK_NOW, DECK_NOW[:7] + [DECK_NOW[0]])
    cur = list(DECK_NOW)
    cur[3] = None                                # unreadable slot gets replaced
    plan = d.plan_swaps(cur, DECK_NOW[:3] + ["Fireball"] + DECK_NOW[4:])
    assert plan == [(3, None, "Fireball")]


# ------------------------------------------------------------------- the swap flow with a fake game


class FakeGame:
    """Replays the REAL swap flow seen live on 2026-11-26 with the saved frames: Decks page -> Collection tab -> tile ->
    popup -> Use -> "select card to be replaced" -> slot -> OK -> Decks page."""

    def __init__(self, killed_after=None, wrong_after_use=False):
        self.f = {k: img(v) for k, v in {
            "deck0": "live_decks_page_0.png", "coll": "live_collection_top.png", "popup": "live_popup_spear_goblins.png",
            "replace": "live_replace_mode.png", "after": "live_replace_after_swap.png", "deck1": "live_decks_page.png",
            "blank": "live_collection_top.png"}.items()}
        self.state = "deck0"
        self.taps, self.bad, self.scrolls = [], [], 0
        self.killed_after, self.wrong_after_use = killed_after, wrong_after_use
        coll = d.read_collection(self.f["coll"])
        self.sg = next(t["centre"] for t in coll if t["name"] == "Spear Goblins")

    def grab(self):
        return self.f[self.state]

    def killed(self):
        return self.killed_after is not None and len(self.taps) >= self.killed_after

    def sleep(self, s):
        pass

    def scroll(self, n):
        self.scrolls += 1

    @staticmethod
    def near(p, q, r=22):
        return abs(p[0] - q[0]) <= r and abs(p[1] - q[1]) <= r

    def tap(self, ref):
        self.taps.append((self.state, tuple(ref)))
        st = self.state
        if st == "deck0" and self.near(ref, d.COLLECTION_TAB):
            self.state = "coll"
        elif st == "coll" and self.near(ref, self.sg):
            self.state = "popup"
        elif st == "popup" and self.near(ref, (198, 716), 15):
            self.state = "blank" if self.wrong_after_use else "replace"
        elif st == "replace" and self.near(ref, d.slot_centre(self.f["replace"], 1), 30):
            self.state = "after"
        elif st == "after" and self.near(ref, (262, 820), 20):
            self.state = "deck1"
        else:
            self.bad.append((st, tuple(ref)))


def run_apply(game, target, tmp_path):
    s = d.Session(game, CFG, shot_dir=tmp_path / "shots", log_path=tmp_path / "log.jsonl")
    return s, d.apply_deck(s, target)


TARGET_ONE_SWAP = ["Knight", "Spear Goblins", "Fireball", "Arrows", "Skeletons", "Giant", "Musketeer", "Mini P.E.K.K.A"]


def test_apply_deck_replays_the_live_flow(tmp_path):
    g = FakeGame()
    s, res = run_apply(g, TARGET_ONE_SWAP, tmp_path)
    assert g.bad == []
    assert [t[0] for t in g.taps] == ["deck0", "coll", "popup", "replace", "after"]
    assert res["swaps"] == [{"slot": 1, "out": "Archers", "in": "Spear Goblins"}]
    assert res["after"] == TARGET_ONE_SWAP
    log = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert log[0]["event"] == "plan" and sum(1 for r in log if r["event"] == "tap") == 5
    assert (tmp_path / "shots").exists() and list((tmp_path / "shots").glob("*.png"))


def test_apply_deck_stops_on_an_unexpected_screen_after_use(tmp_path):
    g = FakeGame(wrong_after_use=True)
    with pytest.raises(d.Stop) as e:
        run_apply(g, TARGET_ONE_SWAP, tmp_path)
    assert "deck_replace" in str(e.value)
    assert len(g.taps) == 3                    # nothing tapped after the unexpected screen
    log = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    assert log[-1]["event"] == "stop" and log[-1]["shot"]


def test_apply_deck_f9_kill_stops_before_the_next_tap(tmp_path):
    g = FakeGame(killed_after=2)
    with pytest.raises(d.Stop) as e:
        run_apply(g, TARGET_ONE_SWAP, tmp_path)
    assert "F9" in str(e.value) and len(g.taps) == 2


def test_apply_deck_refuses_a_deck_it_cannot_read(tmp_path):
    g = FakeGame()
    g.f["deck0"] = np.zeros((868, 524, 3), np.uint8)       # not a Decks page, nor any known page
    with pytest.raises(d.Stop):
        run_apply(g, TARGET_ONE_SWAP, tmp_path)
    assert g.taps == []


def test_apply_deck_max_swaps(tmp_path):
    g = FakeGame()
    s = d.Session(g, CFG)
    with pytest.raises(d.Stop):
        d.apply_deck(s, ["Goblin Cage", "Valkyrie", "Fireball", "Arrows", "Skeletons", "Giant", "Musketeer", "Mini P.E.K.K.A"], max_swaps=1)
    assert g.taps == []


def test_write_deck_applied(tmp_path):
    p = tmp_path / "deck_applied.json"
    d.write_deck_applied({"before": DECK_NOW, "after": TARGET_ONE_SWAP, "swaps": []}, p)
    rec = json.loads(p.read_text())
    assert rec["deck"] == TARGET_ONE_SWAP and "verified" in rec


def test_settle_start_taps_only_ok_on_a_result_page(tmp_path):
    res_img = cv2.imread(str(ROOT / "data" / "screens" / "result_play_again_real.png"))
    home_img = cv2.imread(str(ROOT / "data" / "screens" / "home_menu_full.png"))
    page = d.classify_page(res_img, CFG)
    assert page.name == "busy" and page.details["screen"] == "result_play_again"

    class G(FakeGame):
        def __init__(self):
            super().__init__()
            self.f["res"], self.f["home"] = res_img, home_img
            self.state = "res"

        def tap(self, ref):
            self.taps.append((self.state, tuple(ref)))
            if self.state == "res" and self.near(ref, (364, 790), 25):      # the OK button, not Play Again at x 219
                self.state = "home"
            else:
                self.bad.append((self.state, tuple(ref)))

    g = G()
    s = d.Session(g, CFG)
    assert d.settle_start(s).name == "home"
    assert g.bad == [] and len(g.taps) == 1


def test_settle_start_refuses_a_battle():
    g = FakeGame()
    g.f["deck0"] = cv2.imread(str(ROOT / "data" / "screens" / "battle_hud.png"))
    with pytest.raises(d.Stop):
        d.settle_start(d.Session(g, CFG))
    assert g.taps == []


# ------------------------------------------------------------------------------- the upgrade flow (fake game)


class UpGame:
    """Replays the REAL gold-upgrade flow measured live on 2026-11-26 (Goblin Hut L3 to L4, 50 gold) with the saved frames:
    collection > tile > popup > Upgrade > card detail > Upgrade > Confirm tooltip > Confirm > level-up > tap > popup again."""

    def __init__(self, confirm_frame=None, detail_frame=None):
        self.f = {"coll": img("live3_collection_top.png"), "popup": img("live3_popup_goblin_hut_upgrade.png"),
                  "detail": detail_frame if detail_frame is not None else img("live3_detail_goblin_hut.png"),
                  "confirm": confirm_frame if confirm_frame is not None else img("live3_confirm_tooltip.png"),
                  "levelup": img("live3_levelup_a.png"), "after": img("live3_collection_popup_after_levelup.png")}
        self.hut = next(t["centre"] for t in d.read_collection(self.f["coll"]) if t["name"] in (None, "Goblin Hut") and t["upgradable"])
        use = d.find_use_button(self.f["popup"])
        self.pop_up = d.upgrade_tap(self.f["popup"], use)
        self.det_up = d._centre_of(d.find_gold_buttons(self.f["detail"])[0][0]) if detail_frame is None else None
        self.conf = d._centre_of(d.find_gold_buttons(self.f["confirm"])[0][0]) if confirm_frame is None else None
        self.gap_popup = d.gap_tap_point(self.f["popup"], use)
        self.gap_after = d.gap_tap_point(self.f["after"], d.find_use_button(self.f["after"]))
        self.hdr_popup = d.locate(self.f["popup"], "hdr_card_collection")     # the neutral spot tried first when it is visible
        self.hdr_after = d.locate(self.f["after"], "hdr_card_collection")
        self.state = "coll"
        self.taps, self.bad = [], []

    def grab(self):
        return self.f[self.state]

    def killed(self):
        return False

    def sleep(self, s):
        pass

    def scroll(self, n):
        pass

    def tap(self, ref):
        n = FakeGame.near
        self.taps.append((self.state, tuple(ref)))
        st = self.state
        if st == "popup" and self.hdr_popup and n(ref, self.hdr_popup, 10):
            self.state = "coll"
        elif st == "after" and self.hdr_after and n(ref, self.hdr_after, 10):
            self.state = "coll"
        elif st == "coll" and n(ref, self.hut):
            self.state = "popup"
        elif st == "popup" and n(ref, self.pop_up, 20):
            self.state = "detail"
        elif st == "popup" and n(ref, self.gap_popup, 10):
            self.state = "coll"
        elif st == "detail" and self.det_up and n(ref, self.det_up, 20):
            self.state = "confirm"
        elif st == "confirm" and self.conf and n(ref, self.conf, 20):
            self.state = "levelup"
        elif st == "levelup":
            self.state = "after"
        elif st == "after" and n(ref, self.gap_after, 10):
            self.state = "coll"
        else:
            self.bad.append((st, tuple(ref)))


@pytest.fixture
def hut_named(monkeypatch):
    """The Goblin Hut has no art exemplar yet: name its tile so the flow can find it."""
    real = d.read_collection

    def named(im, art=None):
        out = real(im, art)
        for t in out:
            if t["name"] is None and t["upgradable"]:
                t["name"] = "Goblin Hut"
        return out
    monkeypatch.setattr(d, "read_collection", named)


def test_live_upgrade_pages_are_classified():
    want = {"live3_popup_goblin_hut_upgrade.png": "card_popup", "live3_detail_goblin_hut.png": "card_detail",
            "live3_confirm_tooltip.png": "upgrade_confirm", "live3_levelup_a.png": "levelup", "live3_levelup_b.png": "levelup",
            "live3_collection_popup_after_levelup.png": "card_popup", "live3_collection_top.png": "collection_page"}
    for f, name in want.items():
        assert d.classify_page(img(f), CFG).name == name, f
    det = d.classify_page(img("live3_detail_goblin_hut.png"), CFG)
    assert det.details["upgrade"][0] < det.details["use"][0]             # Upgrade is left of Use; the gem button is further left
    conf = d.classify_page(img("live3_confirm_tooltip.png"), CFG)
    assert conf.details["price"] == 50 and conf.details["digits"] == 2


def test_upgrade_card_full_flow_matches_the_live_run(hut_named, tmp_path):
    g = UpGame()
    s = d.Session(g, CFG, shot_dir=tmp_path)
    rec = d.upgrade_card(s, "Goblin Hut", 50, 1500)
    assert rec["done"] and rec["price"] == 50 and rec["why"] == "confirmed"
    assert g.bad == []
    assert [t[0] for t in g.taps] == ["coll", "popup", "detail", "confirm", "levelup", "after"]      # six taps, popup closed at the end
    assert g.state == "coll"
    assert {"before", "detail", "confirm", "after"} <= set(rec["shots"]) and all(Path(p).exists() for p in rec["shots"].values())


def test_upgrade_card_over_budget_never_taps_upgrade(hut_named):
    g = UpGame()
    rec = d.upgrade_card(d.Session(g, CFG), "Goblin Hut", 50, 40)
    assert not rec["done"] and "budget" in rec["why"]
    assert [t[0] for t in g.taps] == ["coll", "popup"] and g.state == "coll" and g.bad == []


def test_upgrade_card_stops_when_the_detail_page_does_not_appear(hut_named):
    g = UpGame(detail_frame=img("live3_collection_top.png"))
    with pytest.raises(d.Stop) as e:
        d.upgrade_card(d.Session(g, CFG), "Goblin Hut", 50, 1500)
    assert "card_detail" in str(e.value)
    assert [t[0] for t in g.taps] == ["coll", "popup"]


def test_upgrade_card_stops_when_the_confirmation_is_not_a_coin_button(hut_named):
    tip = d.to_ref(img("live3_confirm_tooltip.png")).copy()
    (x, y, w, h), _p, _n = d.find_gold_buttons(tip)[0]
    roi = tip[y:y + h, x + w // 2:x + w]
    coin = cv2.inRange(cv2.cvtColor(roi, cv2.COLOR_BGR2HSV), *d.COIN_HSV) > 0
    roi[coin] = (60, 190, 60)                                        # a gem-priced Confirm: no coin
    g = UpGame(confirm_frame=tip)
    with pytest.raises(d.Stop):
        d.upgrade_card(d.Session(g, CFG), "Goblin Hut", 50, 1500)
    assert [t[0] for t in g.taps] == ["coll", "popup", "detail"]     # nothing tapped on the dialog


def test_upgrade_card_skips_when_bar_is_not_green():
    g = UpGame()
    rec = d.upgrade_card(d.Session(g, CFG), "Arrows", 5, 1500)
    assert not rec["done"] and "not enough cards" in rec["why"] and g.taps == []


def test_upgrade_card_missing_card_is_skipped_not_fatal():
    g = UpGame()
    rec = d.upgrade_card(d.Session(g, CFG), "Valkyrie", 50, 1500)
    assert not rec["done"] and "not found" in rec["why"] and g.taps == []


def test_upgrade_run_caps(hut_named):
    rows = [{"card": "Goblin Hut", "gold": 50}]
    g = UpGame()
    out = d.upgrade_run(d.Session(g, CFG), rows, max_gold=1500, max_upgrades=0)
    assert out["done"] == [] and g.taps == []                                # max-upgrades 0: nothing
    g = UpGame()
    out = d.upgrade_run(d.Session(g, CFG), rows, max_gold=10, max_upgrades=5)
    assert out["done"] == [] and "budget" in out["skipped"][0]["why"] and g.taps == []
    g = UpGame()
    out = d.upgrade_run(d.Session(g, CFG), rows, max_gold=1500, max_upgrades=5)
    assert out["gold_spent"] == 50 and len(out["done"]) == 1


def test_gold_buttons_ignore_gem_like_buttons():
    tip = d.to_ref(img("live3_confirm_tooltip.png")).copy()
    (x, y, w, h), price, nd = d.find_gold_buttons(tip)[0]
    assert price == 50 and nd == 2
    roi = tip[y:y + h, x + w // 2:x + w]
    coin = cv2.inRange(cv2.cvtColor(roi, cv2.COLOR_BGR2HSV), *d.COIN_HSV) > 0
    roi[coin] = (60, 190, 60)
    assert d.find_gold_buttons(tip) == [] and len(d.find_green_buttons(tip)) == 1


def test_deck_pages_are_found_by_structure_at_every_layout():
    """Three window layouts seen live (sidebar, full width, letterboxed): the deck grid + elixir-drop test finds all of them."""
    for f, first in (("decks_page.png", "Knight"), ("live_decks_page.png", "Knight"), ("live2_replace_after_swap_letterboxed.png", "Archers")):
        im = img(f)
        assert d.is_deck_grid(d.to_ref(im)), f
        assert d.read_deck(im)[0][0] == first, f
    assert not d.is_deck_grid(d.to_ref(img("live_collection_top.png")))
    assert d.classify_page(img("live2_replace_after_swap_letterboxed.png"), CFG).name == "deck_replace"
    assert d.classify_page(img("live2_popup_archers_letterboxed.png"), CFG).name == "card_popup"


def test_gap_tap_point_is_outside_the_popup_and_between_columns():
    for f in ("live2_popup_archers_letterboxed.png", "live_popup_goblin_hut_upgrade.png", "live_popup_minions.png"):
        im = img(f)
        use = d.find_use_button(im)
        gx, gy = d.gap_tap_point(im, use)
        assert not (use[0] - 10 <= gx <= use[0] + use[2] + 10), f
        assert 190 <= gy <= 745
        # the gutter pixel column is darker/bluer than card art: no orange/purple badge pixel there
        px = d.to_ref(im)[int(gy), int(gx)]
        assert int(px[0]) > int(px[2]) - 30 or px.max() < 200, (f, px)
