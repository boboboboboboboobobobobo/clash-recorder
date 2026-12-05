"""Round 7 (2026-11-26): draft picks against the offers logged in the two real drafts (state/draft_log.jsonl, matches
20261126-203539_m1 and 20261126-210146_m1, both lost 0-3), bot playability, deck coherence, expensive win conditions,
opponent offers, the card-less transition screen and the blind fallback."""
from pathlib import Path

import cv2
import pytest

from clash_recorder import draft, draftflow as df

ROOT = Path(__file__).resolve().parents[1]
FRAMES = ROOT / "data" / "screens_draft" / "frames"

# (our offer, opponent row read from the saved frame, what the bot took, the card the next blind middle tap took)
D2035 = [
    (["Firecracker", "Spear Goblins", "Mega Minion"], ["Bats", "Phoenix", "Archers"], "Mega Minion", "Arrows"),
    (["Electro Wizard", "Minion Horde", "Hunter"], ["Musketeer", "Inferno Dragon", "Magic Archer"], "Electro Wizard", "Skeletons"),
    (["Cannon Cart", "Elixir Collector", "Mother Witch"], ["Rage", "Bomber"], "Mother Witch", "Spear Goblins"),
    (["Rascals", "Prince", "Royal Ghost"], ["Knight", "Battle Healer", "Valkyrie"], "Prince", "Rocket"),
]
D2101 = [
    (["Knight", "Royal Ghost", "Valkyrie"], ["Dark Prince", "Battle Healer", "Prince"], "Valkyrie", "Electro Wizard"),
    (["Lava Hound", "Graveyard", "Goblin Giant"], ["Giant", "Mortar", "Royal Giant"], "Goblin Giant", "Arrows"),
    (["Fire Spirit", "Ice Spirit", "Heal Spirit"], ["Skeletons", "Goblins", "Skeleton Army"], "Ice Spirit", "Mega Minion"),
    (["Goblin Hut", "Bomb Tower", "Mini P.E.K.K.A"], ["Furnace", "Lumberjack", "Barbarians"], "Mini P.E.K.K.A", "Lightning"),
]


def replay(rounds):
    picked, opp, out = [], [], []
    for offer, oppo, old, blind in rounds:
        opp.append(oppo)
        out.append((old, draft.choose_pick(offer, picked, opponent_offered=opp)))
        picked += [old, blind]
    return out


def test_logged_draft_2035_keeps_its_picks():
    for old, r in replay(D2035):
        assert r["pick"] == old, draft.explain(r)


def test_logged_draft_2101_drops_goblin_giant_for_graveyard_only():
    got = [(old, r["pick"]) for old, r in replay(D2101)]
    assert got == [("Valkyrie", "Valkyrie"), ("Goblin Giant", "Graveyard"), ("Ice Spirit", "Ice Spirit"),
                   ("Mini P.E.K.K.A", "Mini P.E.K.K.A")]
    gg = [x for x in replay(D2101)[1][1]["ranking"] if x["card"] == "Goblin Giant"][0]
    assert gg["breakdown"]["expensive_wc"] < 0


def test_playability_levels():
    assert draft.playability("Giant")[1] == "base"
    assert draft.playability("Balloon")[1] == "specific"
    assert draft.playability("Electro Wizard")[1] in ("data", "generic")
    assert draft.playability("Totally Fake Card")[1] == "generic"
    assert draft.playability("Giant")[0] > draft.playability("Balloon")[0] > draft.playability("Totally Fake Card")[0]
    assert draft.playability("Tornado")[0] < draft.playability("Fireball")[0]       # narrow advisor rule


def test_pushable_win_conditions():
    assert draft.pushable_wc("Hog Rider") and draft.pushable_wc("Giant") and draft.pushable_wc("Graveyard")
    assert not draft.pushable_wc("Sparky") and not draft.pushable_wc("Prince")


def test_expensive_wc_penalty_softer_in_cheap_deck():
    cheap = draft.choose_pick(["Goblin Giant"], ["Skeletons", "Ice Spirit", "The Log", "Bats"])["ranking"][0]["breakdown"]
    dear = draft.choose_pick(["Goblin Giant"], ["Musketeer", "Valkyrie", "Lightning", "Mega Minion"])["ranking"][0]["breakdown"]
    assert dear["expensive_wc"] < cheap["expensive_wc"] < 0
    assert "expensive_wc" not in draft.choose_pick(["Hog Rider"])["ranking"][0]["breakdown"]


def test_fast_cheap_wc_beats_goblin_giant_in_a_heavy_deck():
    r = draft.choose_pick(["Goblin Giant", "Hog Rider"], ["Valkyrie", "Electro Wizard", "Mega Minion"])
    assert r["pick"] == "Hog Rider"


def test_second_win_condition_is_negative():
    bd = draft.choose_pick(["Balloon"], ["Hog Rider", "Fireball", "Knight", "Musketeer"])["ranking"][0]["breakdown"]
    assert bd["win_condition"] < 0


def test_coherence_forces_air_late():
    # 6 picks, one air target and no spell: a card that covers neither leaves the deck unable to cover its needs
    picked = ["Hog Rider", "Knight", "Valkyrie", "Ice Golem", "Mini P.E.K.K.A", "Goblin Gang"]
    r = draft.choose_pick(["Mega Minion", "Barbarians", "Bandit"], picked)
    assert r["pick"] == "Mega Minion"
    bad = [x for x in r["ranking"] if x["card"] == "Barbarians"][0]
    assert bad["breakdown"]["coherence"] < 0


def test_opponent_offers_raise_counters():
    picked = ["Hog Rider", "Fireball"]
    no = draft.choose_pick(["Inferno Tower"], picked)["ranking"][0]["breakdown"]["counters"]
    yes = draft.choose_pick(["Inferno Tower"], picked, opponent_offered=[["Golem", "Giant", "Royal Giant"]])["ranking"][0]
    assert yes["breakdown"]["counters"] > no
    # a win condition the opponent is offered counters to scores lower
    a = draft.choose_pick(["Giant"])["ranking"][0]["total"]
    b = draft.choose_pick(["Giant"], opponent_offered=[["Inferno Tower", "Mini P.E.K.K.A", "Inferno Dragon"]])["ranking"][0]
    assert b["total"] < a and b["breakdown"]["countered_by_opponent"] < 0


def test_meta_synergy_counts():
    bd = draft.choose_pick(["Mini P.E.K.K.A"], ["Giant"])["ranking"][0]["breakdown"]
    assert bd["meta_synergy"] > 0


def test_breakdown_still_sums():
    for _old, r in replay(D2101) + replay(D2035):
        for row in r["ranking"]:
            assert row["total"] == pytest.approx(sum(row["breakdown"].values()), abs=0.01)


# ---------------------------------------------------------------- draftflow
def test_blind_choice_by_cost():
    assert df.blind_choice([None, None, None], []) == 1
    assert df.blind_choice([6, 3, 7], [4, 4, 5, 4]) == 1             # heavy deck: the cheap card
    assert df.blind_choice([None, 5, 2], [5, 5, 6, 4, 5]) == 2
    assert df.blind_choice([3, None, 3], []) in (0, 2)


def _frame(name):
    img = cv2.imread(str(FRAMES / name))
    if img is None:
        pytest.skip("saved real frame missing: " + name)
    return img


def test_transition_screen_is_not_a_pick_screen():
    import json
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    assert df.find_offers(_frame("20261126-210112_000_pick1.png"), cfg) is not None
    assert df.find_offers(_frame("20261126-210115_001_pick2.png"), cfg) is None       # title over an empty arena
    assert df.find_offers(_frame("20261126-210131_007_pick8.png"), cfg) is None


def test_opponent_row_is_read():
    img = _frame("20261126-210118_002_pick3.png")
    m = df.CardMatcher(ROOT / "nonexistent_dir")
    got = [m.identify(df.crop(img, b))[0] for b in df.opponent_boxes(img)]
    assert got == ["Giant", "Mortar", "Royal Giant"]


def test_runner_skips_transition_and_passes_opponent_offers(tmp_path, monkeypatch):
    import json
    from tests.test_draftflow import Env, run
    monkeypatch.setattr(df, "load_draft_extra", lambda *a, **k: 0)
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    p1, tr, p3 = (_frame(n) for n in ("20261126-210112_000_pick1.png", "20261126-210115_001_pick2.png",
                                      "20261126-210118_002_pick3.png"))
    seen = []

    def picker(off, picked=(), opponent_offered=None):
        seen.append((list(off), [list(x) for x in (opponent_offered or [])]))
        return {"pick": off[-1], "ranking": [{"card": off[-1], "total": 1, "breakdown": {}, "notes": []}], "summary": {}}

    env = Env([p1, tr, tr, tr, tr, p3, p3])
    env.auto_from = 1
    logs = []
    r = df.DraftRunner(env, cfg, df.CardMatcher(tmp_path / "none"), logs.append, frames_dir=tmp_path / "f",
                       cards_dir=tmp_path / "c", picker=picker, confirm_ticks=1, save_frames=False, after_pick_s=0.0)
    run(r, 12)
    picks = [x for x in logs if x.get("event") == "pick"]
    assert [p["offered"] for p in picks][:2] == [["Knight", "Royal Ghost", "Valkyrie"], ["Lava Hound", "Graveyard", "Goblin Giant"]]
    assert all(None not in p["offered"] for p in picks)          # the empty transition frames were never 'picked'
    assert seen[1][1] == [["Dark Prince", "Battle Healer", "Prince"], ["Giant", "Mortar", "Royal Giant"]]
