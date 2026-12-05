"""Draft agent 2026-11-27: pro draft principles (data/draft_principles.json), denial / split evidence, pick-flow robustness, the drafted deck
reaching the advisor (advise.draft_inputs) and the play-everything net for draft matches (advise.draft_overlay). Situations from the logged drafts
(state/draft_log.jsonl) and draft matches 203539_m1, 210146_m1, 112603_m1 (notes/improvement_log.md, 2026-11-27 entry)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
from clash_recorder import draft, draftflow as df  # noqa: E402
from test_play import KB  # noqa: E402
from test_round9 import st  # noqa: E402

DECK_112603 = ["Fireball", "Electro Wizard", "Balloon", "Bomb Tower", "Arrows", "Skeletons", "Valkyrie", "Spear Goblins"]
DECK_203539 = ["Mega Minion", "Arrows", "Electro Wizard", "Skeletons", "Mother Witch", "Spear Goblins", "Prince", "Rocket"]


# ------------------------------------------------------------------------------------------------ principles data + scorer
def test_principles_file_is_sourced_and_complete():
    doc = json.loads((ROOT / "data" / "draft_principles.json").read_text(encoding="utf-8"))
    for p in doc["principles"]:
        assert p["src"] and all(s in doc["sources"] for s in p["src"]), p["id"]
        assert p["why"] and p["rule"]
    for name in ("Raging Prince", "Rocket Silo", "Santa Hog Rider", "Warmth", "Wizard Trio", "Baby Goblins", "Barbarian Launcher", "Heal",
                 "Royal Chef", "Dagger Duchess", "Cannoneer"):
        assert name in doc["unplayable"]


def test_unplayable_and_tower_troops_are_excluded_and_little_prince_costs_3():
    for name in ("Raging Prince", "Royal Chef", "Cannoneer", "Heal", "Santa Hog Rider"):
        assert draft.info(name)["excluded"], name
    assert draft.info("Little Prince")["cost"] == 3
    r = draft.choose_pick(["Raging Prince", "Knight", "Royal Chef"])
    assert r["pick"] == "Knight"


def test_buildings_only_units_are_not_air_defence():
    assert not draft.info("Golem")["air"] and not draft.info("Lava Hound")["air"]
    assert draft.info("Electro Wizard")["air"] and draft.info("Musketeer")["air"]


def test_second_win_condition_costs_from_the_first_picks():
    bd = draft.choose_pick(["Royal Giant"], picked=["Hog Rider"])["ranking"][0]["breakdown"]
    assert bd["win_condition"] <= -2.0
    cheap = draft.choose_pick(["Miner"], picked=["Hog Rider"])["ranking"][0]["breakdown"]
    assert bd["win_condition"] < cheap["win_condition"] < 0          # a chip secondary costs less


def test_soft_needs_reward_the_missing_big_spell_late():
    picked = ["Hog Rider", "Knight", "Musketeer", "Zap", "Cannon", "Skeletons"]
    r = draft.choose_pick(["Fireball", "Archers", "Ice Spirit"], picked=picked)
    assert r["pick"] == "Fireball"
    assert r["ranking"][0]["breakdown"]["needs_soft"] > 0


def test_denial_weight_follows_the_split_evidence():
    assert draft.deny_weight_for(True) > draft.deny_weight_for(None) > draft.deny_weight_for(False) == 0.0
    # a card that hard-counters our win condition is worth more to deny
    assert draft.deny_value("Inferno Tower", ["Giant"]) > draft.deny_value("Inferno Tower", [])
    on = draft.choose_pick(["Inferno Tower"], picked=["Giant"], split=True)["ranking"][0]["breakdown"]
    off = draft.choose_pick(["Inferno Tower"], picked=["Giant"], split=False)["ranking"][0]["breakdown"]
    assert on.get("deny", 0) > 0 and "deny" not in off


def test_bot_outcome_term_from_logs():
    r = draft.choose_pick(["Goblin Cage"])["ranking"][0]
    assert r["breakdown"].get("bot_outcome", 0) < 0          # 28 plays in 35 matches: the bot rarely plays it


def test_logged_draft_1125_keeps_its_good_picks_and_breakdown_sums():
    offers = [["Freeze", "Fireball", "Poison"], ["Hunter", "Musketeer", "Electro Wizard"], ["X-Bow", "Balloon", "Lava Hound"],
              ["Royal Recruits", "Bomb Tower", "Barbarian Hut"], ["Arrows", "Barbarian Barrel", "Royal Delivery"],
              ["Tombstone", "Ice Spirit", "Skeletons"], ["Valkyrie", "Rascals", "Fisherman"], ["Spear Goblins", "Princess", "Phoenix"]]
    mine = []
    for o in offers:
        r = draft.choose_pick(o, picked=mine)
        for row in r["ranking"]:
            assert row["total"] == pytest.approx(sum(row["breakdown"].values()), abs=0.01)
        mine.append(r["pick"])
    assert mine == DECK_112603
    s = draft.deck_summary(mine)
    assert s["unmet_needs"] == [] and 3.0 <= s["avg_elixir"] <= 3.8


# ------------------------------------------------------------------------------------------------ pick flow
class _R:
    """A DraftRunner shell for split_evidence only."""
    split_evidence = df.DraftRunner.split_evidence

    def __init__(self, passed, rows):
        self.passed, self.opp_rows_by_pick = passed, rows


def test_split_evidence():
    # the 11:25 draft: our passed cards never showed up in the opponent's next rows
    assert _R([["Freeze", "Poison"], ["Hunter", "Musketeer"], ["X-Bow", "Lava Hound"]],
              [["Rocket", "Earthquake", "Freeze"], ["Skeleton Dragons", "Inferno Dragon", "Wizard"], ["Ram Rider", "Wall Breakers", "Mega Knight"]]
              ).split_evidence() is False
    assert _R([["Freeze", "Poison"], ["Hunter"]], [["A", "B", "C"], ["Poison", "D", "E"]]).split_evidence() is True
    assert _R([["Freeze", "Poison"]], [["A", "B", "C"]]).split_evidence() is None


def test_write_draft_deck_is_atomic_and_lists_named_cards(tmp_path):
    p = df.write_draft_deck(["Hog Rider", "unknown_2", "Zap"], tmp_path / "d.json", now=123.0)
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert doc["deck"] == ["Hog Rider", "Zap"] and doc["unknown"] == ["unknown_2"] and doc["wall"] == 123.0
    assert not list(tmp_path.glob("*.tmp"))


def _runner_env():
    import test_draftflow as tdf
    return tdf


@pytest.fixture(autouse=True)
def _keep_draft_doc(monkeypatch):
    """DraftRunner merges data/draft_extra.json into draft.load()'s cached document (Void 3 -> 5); keep it untouched for test_draft.py."""
    monkeypatch.setattr(df, "load_draft_extra", lambda *a, **k: 0)


def _cards(tmp_path):
    import cv2
    tdf = _runner_env()
    d = tmp_path / "cards"
    d.mkdir(exist_ok=True)
    for n in tdf.NAMES:
        cv2.imwrite(str(d / f"{n}.png"), tdf.draft_frame([n, n, n])[300:477, tdf.XS[0]:tdf.XS[0] + 136])
    return d


def test_live_runner_never_taps_a_screen_without_the_title(tmp_path):
    tdf = _runner_env()
    env = tdf.Env([tdf.draft_frame(["Knight", "Zap", "Giant"])])
    r = df.DraftRunner(env, tdf.CFG, df.CardMatcher(tmp_path / "none"), [].append, frames_dir=tmp_path / "f", cards_dir=tmp_path / "o",
                       timeout_s=5)
    tdf.run(r)
    assert env.clicks == [] and r.stopped          # synthetic drop rows (no 'Choose Your Card' title) are never a pick screen


def test_unnamed_offers_wait_before_the_cost_fallback(tmp_path):
    tdf = _runner_env()
    env = tdf.Env([tdf.draft_frame(["N1 new", "N2 new", "N3 new"])])
    logs = []
    r = df.DraftRunner(env, tdf.CFG, df.CardMatcher(tmp_path / "none", use_cardart=False), logs.append, frames_dir=tmp_path / "f",
                       cards_dir=tmp_path / "o", require_real=False)
    t = 0.0
    while t < 2.5:
        r.tick(t)
        t += 0.3
    assert env.clicks == []                           # still re-reading
    while t < 5.0 and not env.clicks:
        r.tick(t)
        t += 0.3
    assert len(env.clicks) == 1


def test_draft_finishes_cleanly_when_no_battle_follows(tmp_path):
    tdf = _runner_env()
    offers = [[tdf.NAMES[(i + k) % 10] for k in range(3)] for i in range(8)]
    env = tdf.Env([tdf.draft_frame(o) for o in offers] + [tdf.home_frame()])
    env.auto_from = 8
    logs = []
    r = tdf.runner(env, _cards(tmp_path), tmp_path, logs, complete_grace_s=5.0, deck_path=tmp_path / "deck.json")
    tdf.run(r, 300)
    assert r.done and "no battle seen" in r.reason and len(r.picked) == 8
    assert json.loads((tmp_path / "deck.json").read_text(encoding="utf-8"))["deck"] == r.picked


def test_eighth_pick_is_retried_when_the_tap_did_not_register(tmp_path):
    tdf = _runner_env()
    offers = [[tdf.NAMES[(i + k) % 10] for k in range(3)] for i in range(8)]
    frames = [tdf.draft_frame(o) for o in offers]

    class Sticky(tdf.Env):
        def click(self, pt):
            self.clicks.append(pt)
            if len(self.clicks) != 8:           # the 8th tap does not register once
                self.i += 1

    env = Sticky(frames + [tdf.battle_frame()])
    r = tdf.runner(env, _cards(tmp_path), tmp_path, [])
    tdf.run(r, 300)
    assert len(env.clicks) == 9 and len(r.picked) == 8


# ------------------------------------------------------------------------------------------------ advisor: drafted deck
def test_draft_inputs_resolves_unnamed_by_cost_and_drops_foreign_names():
    s = st(5.0, ["Skeleton Army", None, "Arrows", None], t=30.0, costs=[3, 6, 3, None], conf=[0.5, 0.0, 1.0, 0.0])
    s["draft_deck"] = DECK_203539
    out, kb2 = advise.draft_inputs(s, KB, {})
    names = [h.get("card") for h in out["hand"]]
    assert names[1] == "Rocket" and out["hand"][1]["draft_guess"]            # the only 6-elixir drafted card
    assert names[2] == "Arrows"
    assert names[0] in (None, "Skeletons", "Mega Minion", "Electro Wizard", "Mother Witch", "Spear Goblins", "Prince")
    assert names[0] != "Skeleton Army"
    assert kb2["your_deck_inferred"] == DECK_203539 and out["deck"] == DECK_203539


def test_draft_inputs_rejects_a_different_deck():
    mem = {}
    s = st(5.0, ["Giant", "Knight", "Goblin Cage", "Archers"], t=30.0, costs=[5, 3, 4, 3])
    s["draft_deck"] = DECK_112603
    out, _ = advise.draft_inputs(s, KB, mem)
    assert mem["draft"]["rejected"] and [h["card"] for h in out["hand"]] == ["Giant", "Knight", "Goblin Cage", "Archers"]


def test_load_draft_deck_binds_to_one_fresh_match(tmp_path, monkeypatch):
    p = tmp_path / "draft_deck.json"
    df.write_draft_deck(DECK_112603, p, now=1000.0)
    monkeypatch.setattr(advise, "DRAFT_DECK_PATH", p)
    advise._DRAFT_FILE.clear()
    s1 = {"run": "r", "match": 1, "wall": 1060.0}
    assert advise.load_draft_deck(s1) == DECK_112603
    assert advise.load_draft_deck({"run": "r", "match": 2, "wall": 1300.0}) is None     # the next match is not the draft match
    advise._DRAFT_FILE.clear()
    assert advise.load_draft_deck({"run": "r", "match": 3, "wall": 1000.0 + advise.DRAFT_DECK_MAX_AGE_S + 5}) is None
    advise._DRAFT_FILE.clear()


# ------------------------------------------------------------------------------------------------ advisor: play-everything net
def _draft_state(elixir, hand, t, **kw):
    s = st(elixir, hand, t=t, **kw)
    s["draft_deck"] = DECK_112603
    return s


def test_opening_at_the_cap_plays_a_troop_in_the_back_in_a_draft_match():
    s = _draft_state(10.0, ["Fireball", "Electro Wizard", "Balloon", "Bomb Tower"], t=4.0)
    out = advise.advise(s, KB, 1.0, {})
    assert out["action"] == "play" and out["rule"] == "draft_cap_back" and out["card"] == "Electro Wizard", out.get("why")
    assert out["to_ref"][1] > advise.MY_TOWER_Y          # behind the princess tower
    # round 19 (live 20261127-163128_m3 / m4 leaked ~5 elixir at the opening): the same board without a drafted deck now plays the light troop
    # behind the tower too (only the opening branch; later holds at the cap stay draft-only)
    s2 = st(10.0, ["Fireball", "Electro Wizard", "Balloon", "Bomb Tower"], t=4.0)
    o2 = advise.advise(s2, KB, 1.0, {})
    assert o2["action"] == "hold" or (o2["card"] == "Electro Wizard" and o2["to_ref"][1] > advise.MY_TOWER_Y)


def test_cap_net_never_casts_a_spell_and_uses_a_building_mid_match():
    out = advise.advise(_draft_state(10.0, ["Fireball", "Arrows", "Balloon", "Bomb Tower"], t=60.0), KB, 1.0, {})
    assert out["action"] == "play" and out.get("card") not in ("Fireball", "Arrows"), out.get("why")


def test_double_elixir_cap_is_lower():
    mem = {}
    hand = ["Fireball", "Electro Wizard", "Arrows", "Bomb Tower"]
    out = advise.draft_overlay(_draft_state(9.2, hand, t=130.0), KB, 1.0, mem, {"action": "hold", "why": "x"})
    assert out["action"] == "play"
    out = advise.draft_overlay(_draft_state(9.2, hand, t=60.0), KB, 1.0, mem, {"action": "hold", "why": "x"})
    assert out["action"] == "hold"


def test_stuck_spell_is_cycled_after_90_s():
    mem = {"r5": {"hand_since": {"Rocket": 0.0}}}
    s = st(9.0, ["Rocket", "Skeletons", "Arrows", "Mega Minion"], t=100.0)
    s["draft_deck"] = DECK_203539
    out = advise.draft_overlay(s, KB, 1.0, mem, {"action": "hold", "why": "no threat"})
    assert out["action"] == "play" and out["card"] == "Rocket" and out["rule"] == "draft_dead_spell"
    mem2 = {"r5": {"hand_since": {"Rocket": 50.0}}}
    assert advise.draft_overlay(s, KB, 1.0, mem2, {"action": "hold", "why": "no threat"})["action"] == "hold"


# ------------------------------------------------------------------------------------------------ bot outcome stats
def test_match_card_stats_counts_plays_and_hand_time():
    sys.path.insert(0, str(ROOT / "tools"))
    import bot_card_stats as b
    ev = [{"type": "card_drawn", "slot": 0, "t": 0.0, "card": "Knight"}, {"type": "card_played", "slot": 0, "t": 10.0, "card": "Knight"},
          {"type": "card_drawn", "slot": 0, "t": 11.0, "card": "Rocket"}, {"type": "match_end", "duration_s": 71.0}]
    out = b.match_card_stats(ev)
    assert out["Knight"] == {"plays": 1, "hand_s": 10.0}
    assert out["Rocket"]["plays"] == 0 and out["Rocket"]["hand_s"] == pytest.approx(60.0)
