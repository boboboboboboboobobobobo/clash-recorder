"""Tests for clash_recorder.draftscore (the Triple Draft deck scorer) and the deck-strip resync in draftflow (2026-12-07)."""
import itertools
import json
import random
from pathlib import Path

import cv2
import pytest

from clash_recorder import draftflow as df
from clash_recorder import draftscore as ds

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
FRAMES = ROOT / "data" / "screens_draft" / "frames"


def draft_deck(offers, rollouts=20):
    deck = []
    for o in offers:
        deck.append(ds.choose_pick(o, picked=list(deck), rollouts=rollouts)["pick"])
    return deck


def feasible(offers, pred):
    return any(pred(list(c)) for c in itertools.product(*offers))


def random_offers(seed):
    p = list(ds.pool())
    random.Random(seed).shuffle(p)
    return [p[3 * i:3 * i + 3] for i in range(8)]


def counts(deck):
    return ds.checklist(deck)["counts"]


def test_checklist_penalises_missing_basics_and_three_spells():
    good = ["Hog Rider", "Fireball", "Zap", "Musketeer", "Valkyrie", "Knight", "Cannon", "Archers"]
    spells3 = ["Hog Rider", "Fireball", "Zap", "Arrows", "Valkyrie", "Knight", "Cannon", "Archers"]
    no_wc = ["Knight", "Fireball", "Zap", "Musketeer", "Valkyrie", "Archers", "Cannon", "Skeletons"]
    no_air = ["Hog Rider", "Fireball", "Zap", "Valkyrie", "Knight", "Mini P.E.K.K.A", "Cannon", "Skeletons"]
    g = ds.checklist(good)
    assert g["counts"]["wc"] == 1 and g["counts"]["air"] >= 2 and g["counts"]["big"] == 1 and g["counts"]["small"] == 1
    assert all(ok for iid, ok, _p, _d in g["items"] if iid in ("win_condition", "air_defence", "big_spell", "small_spell", "spell_count"))
    for bad in (spells3, no_wc, no_air):
        assert ds.checklist(bad)["score"] < g["score"]


def test_always_takes_a_win_condition_and_air_defence_when_available():
    for seed in range(8):
        offers = random_offers(seed)
        need = lambda d: counts(d)["wc"] >= 1 and counts(d)["air"] >= 2   # noqa: E731
        if not feasible(offers, need):
            continue
        deck = draft_deck(offers)
        c = counts(deck)
        assert c["wc"] >= 1, (seed, deck)
        assert c["air"] >= 2, (seed, deck)


def test_never_a_third_win_condition_when_a_non_wc_is_offered():
    picked = ["Hog Rider", "Balloon", "Zap", "Fireball", "Knight", "Archers"]
    r = ds.choose_pick(["Giant", "Royal Giant", "Musketeer"], picked=picked)
    assert r["pick"] == "Musketeer"
    r = ds.choose_pick(["Goblin Barrel", "Valkyrie", "Graveyard"], picked=picked[:5])
    assert r["pick"] == "Valkyrie"


def test_no_three_spell_deck_when_avoidable():
    spells = ["Fireball", "Zap", "Arrows", "Poison", "Rocket", "The Log", "Lightning", "Tornado"]
    troops = ["Hog Rider", "Musketeer", "Valkyrie", "Knight", "Archers", "Baby Dragon", "Mini P.E.K.K.A", "Ice Spirit"]
    offers = [[s, spells[(i + 3) % 8], t] for i, (s, t) in enumerate(zip(spells, troops))]
    deck = draft_deck(offers)
    assert counts(deck)["spells"] <= 2, deck
    assert counts(deck)["big"] >= 1 and counts(deck)["small"] >= 1, deck


def test_average_cost_stays_in_window_when_possible():
    for seed in range(10, 16):
        offers = random_offers(seed)
        if not feasible(offers, lambda d: 3.0 <= sum(ds.card(c)["cost"] for c in d) / 8 <= 4.0):
            continue
        deck = draft_deck(offers)
        avg = sum(ds.card(c)["cost"] for c in deck) / 8
        assert 3.0 <= avg <= 4.0, (seed, deck, avg)


def test_choose_pick_shape_and_reproducible():
    a = ds.choose_pick(["Battle Healer", "Prince", "Rascals"], picked=["Zap", "Archers"])
    b = ds.choose_pick(["Battle Healer", "Prince", "Rascals"], picked=["Zap", "Archers"])
    assert a["pick"] == b["pick"] and a["pick"] in ("Battle Healer", "Prince", "Rascals")
    assert {r["card"] for r in a["ranking"]} == {"Battle Healer", "Prince", "Rascals"}
    assert "lookahead" in a["ranking"][0]["breakdown"] and "avg_elixir" in a["summary"]
    # last pick: no look-ahead needed, still a valid answer
    last = ds.choose_pick(["Wizard", "Electro Dragon", "Hunter"], picked=["Zap", "Archers", "Prince", "Wall Breakers", "Rocket", "Guards", "Mini P.E.K.K.A"])
    assert last["pick"] in ("Wizard", "Electro Dragon", "Hunter")


def test_deny_term_only_with_split_evidence():
    # passing a hard counter of our deck costs points only when passed cards may reach the opponent
    assert ds.deny_penalty("Knight", ["Knight", "Zap"], ["Hog Rider"], split=False)[0] == 0.0
    assert ds.deny_penalty("Knight", ["Knight", "Zap"], ["Hog Rider"], split=True)[0] <= 0.0


def test_advisor_gaps_lists_cards_without_rules(monkeypatch):
    # every pool card has an advisor rule today (Mother Witch got a cardlogic entry), so the coverage of one card is faked here
    real = ds.coverage
    monkeypatch.setattr(ds, "coverage", lambda name: "data" if name == "Mother Witch" else real(name))
    ds._C.pop("c:Mother Witch", None)
    try:
        gaps = ds.advisor_gaps(["Wizard", "Mother Witch", "Knight", "unknown_3"])
    finally:
        ds._C.pop("c:Mother Witch", None)
    assert gaps == ["Mother Witch"]


# ---------------------------------------------------------------- draftflow deck strip (real saved frames of the 2026-12-06 draft)
def _frame(name):
    f = cv2.imread(str(FRAMES / name))
    if f is None:
        pytest.skip("saved draft frame missing")
    return f


def test_strip_reads_the_drafted_cards():
    f = _frame("20261206-110027_000_pick1.png")
    got = df.read_strip(f, df.CardMatcher())
    assert got == ["Zap", "Archers", "Prince", "Wall Breakers", "Rocket", "Guards"]
    assert df.read_strip(_frame("20261206-105939_006_pick1.png"), df.CardMatcher()) == []


class Env:
    def __init__(self, frames, advance=True):
        self.frames, self.i, self.clicks, self.advance = frames, 0, [], advance

    def grab(self):
        f = self.frames[min(self.i, len(self.frames) - 1)]
        return f.copy(), (0, 0, f.shape[1], f.shape[0])

    def click(self, pt):
        self.clicks.append(pt)
        if self.advance:
            self.i += 1

    def key_down(self, vk):
        return False

    def in_front(self):
        return True

    def covered(self):
        return False

    def rect(self):
        f = self.frames[min(self.i, len(self.frames) - 1)]
        return (0, 0, f.shape[1], f.shape[0])


def _run(r, n, until=None):
    t = 0.0
    for _ in range(n):
        r.tick(t)
        t += 0.5
        if r.stopped or r.done or (until and until()):
            break


def test_restart_mid_draft_resyncs_from_the_strip(tmp_path, monkeypatch):
    monkeypatch.setattr(df, "load_draft_extra", lambda *a, **k: 0)
    f7, f8 = _frame("20261206-110027_000_pick1.png"), _frame("20261206-110031_002_pick2.png")
    env = Env([f7, f8, f8])
    logs = []
    mid = lambda off, picked=(), **k: {"pick": off[1] if len(off) > 1 else off[0], "ranking": [], "summary": {}}   # noqa: E731
    r = df.DraftRunner(env, CFG, df.CardMatcher(), logs.append, frames_dir=tmp_path / "f", cards_dir=tmp_path / "c",
                       picker=mid, confirm_ticks=1, save_frames=False, after_pick_s=1.0)
    _run(r, 30, until=lambda: len(env.clicks) >= 2)
    picks = [x for x in logs if x.get("event") == "pick"]
    assert picks[0]["pick_no"] == 7 and picks[0]["picked_before"][:6] == ["Zap", "Archers", "Prince", "Wall Breakers", "Rocket", "Guards"]
    assert picks[0]["chosen"] == "Mini P.E.K.K.A"
    assert len(r.picked) == 8 and r.complete and len(env.clicks) == 2


def test_unregistered_tap_is_retried_not_abandoned(tmp_path, monkeypatch):
    monkeypatch.setattr(df, "load_draft_extra", lambda *a, **k: 0)
    f6 = _frame("20261206-110007_017_pick6.png")
    env = Env([f6], advance=False)          # the game ignores the taps (as on pick 6 at 11:00:02-11:00:13)
    logs = []
    first = lambda off, picked=(), **k: {"pick": off[0], "ranking": [], "summary": {}}   # noqa: E731
    r = df.DraftRunner(env, CFG, df.CardMatcher(), logs.append, frames_dir=tmp_path / "f", cards_dir=tmp_path / "c",
                       picker=first, confirm_ticks=1, save_frames=False, after_pick_s=1.0, max_actions=4)
    _run(r, 60)
    assert len(env.clicks) == 4 and "max actions" in r.reason
    assert len(r.picked) in (5, 6) and r.picked[:5] == ["Zap", "Archers", "Prince", "Wall Breakers", "Rocket"]
    assert len({c[1] for c in env.clicks}) == 2          # retries alternate between the centre and the upper art
    assert not [x for x in logs if "same offer" in str(x.get("why", ""))]


def test_strip_is_found_in_the_taller_window():
    """The 650x1200 window shows the deck strip 12 px lower than the 626x1203 one; it read as empty and picks would have been dropped."""
    import cv2
    f = Path(__file__).resolve().parent / "fixtures" / "draft_pick6_650x1200.png"
    if not f.exists():
        pytest.skip("local screenshot missing")
    assert df.read_strip(cv2.imread(str(f)), df.CardMatcher()) == ["Night Witch", "Guards", "Witch", "Fireball", "Goblin Cage"]


def test_simulated_strengths_replace_tier_and_advisor_points(tmp_path, monkeypatch):
    import json
    f = tmp_path / "sim.json"
    f.write_text(json.dumps({"points_per_win": 10.0, "own": {"Knight": 0.1, "Giant": -0.1}, "opp": {}}), encoding="utf-8")
    monkeypatch.setattr(ds, "SIM_PATH", f)
    ds._C.clear()
    try:
        items = {x[0]: x[2] for x in ds.checklist(["Knight", "Giant", "Arrows"])["items"]}
        assert items["simulated"] == 0.0 and "tier" not in items and "advisor_rules" not in items
        assert {x[0]: x[2] for x in ds.checklist(["Knight"])["items"]}["simulated"] == 1.0
        monkeypatch.setattr(ds, "SIM_ON", False)
        ds._C.clear()
        assert "tier" in {x[0] for x in ds.checklist(["Knight"])["items"]}
    finally:
        ds._C.clear()
