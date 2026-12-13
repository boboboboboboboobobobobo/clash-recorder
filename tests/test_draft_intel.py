"""draft_intel: opponent deck probabilities from the Triple Draft log, strategy hints, storage, and a check on the saved real drafts."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clash_recorder import draft_intel as di  # noqa: E402


def pick(wall, no, offered, chosen, opp=None):
    return {"wall": wall, "event": "pick", "pick_no": no, "offered": offered, "chosen": chosen, "opponent_offered": opp}


def synth_log(complete_rows=True):
    """8 rounds; our offers/picks and the opponent's rows (all read, or round 3 half unread)."""
    offers = [["Zap", "Arrows", "Tornado"], ["Archers", "Minions", "Firecracker"], ["Prince", "Rascals", "Battle Healer"],
              ["Wall Breakers", "Balloon", "Electro Giant"], ["Rocket", "Freeze", "Earthquake"], ["Guards", "Fire Spirit", "Skeleton Barrel"],
              ["Knight", "Valkyrie", "Royal Ghost"], ["Ice Spirit", "Skeletons", "Bats"]]
    chosen = ["Zap", "Archers", "Prince", "Wall Breakers", "Rocket", "Guards", "Valkyrie", "Skeletons"]
    opp = [["Giant Snowball", "Hog Rider", "Barbarian Barrel"], ["Fireball", "Ice Wizard", "Spear Goblins"], ["Goblin Machine", "Mortar", "Giant"],
           ["Goblin Barrel", "Cannon", "Giant"], ["Poison", "Lightning", "Mega Knight"], ["Tombstone", "Bomber", "Princess"],
           ["Miner", "Wizard", "Baby Dragon"], ["Flying Machine", "Mega Minion", "Skeleton Army"]]
    if not complete_rows:
        opp[2] = [None, None, "Giant"]
    recs = [{"wall": 99.0, "event": "start"}]
    for i in range(8):
        recs.append(pick(100.0 + i, i + 1, offers[i], chosen[i], opp[i]))
    recs.append({"wall": 120.0, "event": "draft_complete", "partial": False, "deck": chosen, "offers": offers})
    return recs, chosen, offers, opp


def test_parse_merges_retries_and_splits_drafts():
    recs, chosen, offers, _ = synth_log()
    recs.insert(3, pick(101.5, 2, ["Archers", None, "Firecracker"], "Archers", ["Fireball", None, None]))     # a retry of round 2, worse read
    recs += [{"wall": 200.0, "event": "start"}, pick(201.0, 1, ["Zap", "Arrows", "Tornado"], "Zap", [None, None, None]),
             pick(202.0, 2, ["Archers", "Minions", "Firecracker"], "Archers", [None, "Ice Wizard", None])]       # interrupted second draft
    ds = di.parse_drafts(recs)
    assert len(ds) == 2 and ds[0]["complete"] and not ds[1]["complete"]
    d = ds[0]
    assert len(d["rounds"]) == 8 and d["deck"] == chosen
    r2 = d["rounds"][1]
    assert r2["offered"] == offers[1] and r2["opp_row"] == ["Fireball", "Ice Wizard", "Spear Goblins"]     # the better-read row wins slot by slot
    assert r2["passed"] == ["Minions", "Firecracker"]                                                      # our pick is not "passed"


def test_pick_number_reset_splits_drafts_without_start_events():
    recs = [pick(1, 1, ["A", "B", "C"], "A"), pick(2, 2, ["D", "E", "F"], "D"), pick(3, 1, ["G", "H", "I"], "G")]
    ds = di.parse_drafts(recs)
    assert [len(d["rounds"]) for d in ds] == [2, 1]


def test_row_probabilities_and_totals():
    recs, *_ = synth_log()
    opp = di.OppDeck.from_draft(di.parse_drafts(recs)[0])
    assert opp.exhaustive and opp.rows_complete == 8
    assert abs(sum(opp.probs().values()) - 8.0) < 0.3               # one card per round (a card in two rows is counted once: a little under 8)
    for k, rp in enumerate(opp._row_p):
        assert abs(sum(rp.values()) + opp._unk[k] - 1.0) < 1e-6
    assert opp.p_has("Hog Rider") > opp.p_has("Barbarian Barrel")   # higher tier is the likelier pick
    assert opp.p_has("Giant") > opp.p_has("Mortar") * 0.5           # a card in two rows has two chances
    assert 0.0 <= min(opp.probs().values()) and max(opp.probs().values()) <= 1.0


def test_cannot_have_only_when_all_rows_read():
    recs, *_ = synth_log()
    opp = di.OppDeck.from_draft(di.parse_drafts(recs)[0])
    assert opp.is_impossible("Sparky") and opp.p_has("Sparky") == 0.0
    assert "Sparky" in opp.cannot_have(["Sparky", "Hog Rider"]) and "Hog Rider" not in opp.cannot_have(["Sparky", "Hog Rider"])
    recs2, *_ = synth_log(complete_rows=False)
    part = di.OppDeck.from_draft(di.parse_drafts(recs2)[0])
    assert not part.exhaustive and part.cannot_have(["Sparky"]) == [] and not part.is_impossible("Sparky")
    assert 0 < part.p_has("Sparky") < 0.05                           # an unread slot could hold it
    assert 0.2 < part.unknown_mass < 1.0


def test_passed_cards_follow_the_split_evidence():
    recs, *_ = synth_log()
    d = di.parse_drafts(recs)[0]
    assert di.split_evidence(d["rounds"]) is False                  # 7 transitions read, no passed card ever shows up in their rows
    opp0 = di.OppDeck.from_draft(d)
    assert opp0.p_pass == 0.0 and opp0.p_has("Arrows") == 0.0
    d["rounds"][4]["opp_row"] = ["Arrows", "Poison", "Mega Knight"]  # a card we passed in round 1 appears later: evidence flips
    assert di.split_evidence(d["rounds"]) is True
    opp1 = di.OppDeck.from_draft(d)
    assert opp1.p_pass == di.P_PASS[True] and opp1.p_has("Tornado") > 0.05


def test_observe_raises_seen_cards_and_lowers_row_mates():
    recs, *_ = synth_log()
    opp = di.OppDeck.from_draft(di.parse_drafts(recs)[0])
    before = {c: opp.p_has(c) for c in ("Cannon", "Goblin Barrel", "Tombstone", "Bomber")}
    opp.observe({"Cannon": 2, "Skeletons": 3})
    assert opp.p_has("Cannon") > before["Cannon"] + 0.2
    assert opp.p_has("Goblin Barrel") < before["Goblin Barrel"]     # same round: they took the Cannon
    assert opp.p_has("Tombstone") == pytest.approx(before["Tombstone"])
    assert opp.p_has("Skeleton Army") > 0.5                          # 'Skeletons' is the Skeleton Army sprite family: the one family member in the rows
    assert abs(sum(opp.probs().values()) - 8.0) < 0.2
    opp.observe({"Heal Spirit": 1})                                  # outside a closed pool: unexplained, probability stays 0
    assert opp.p_has("Heal Spirit") == 0.0 and opp.unexplained == ["Heal Spirit"]


def test_seen_outside_the_rows_counts_while_a_slot_is_unread():
    recs, *_ = synth_log(complete_rows=False)
    opp = di.OppDeck.from_draft(di.parse_drafts(recs)[0])
    base = opp.p_has("Heal Spirit")
    opp.observe({"Heal Spirit": 2})
    assert opp.p_has("Heal Spirit") > base and opp.unexplained == []


def test_helpers_win_conditions_and_spells():
    recs, *_ = synth_log()
    opp = di.OppDeck.from_draft(di.parse_drafts(recs)[0])
    wcs = dict(opp.win_conditions(0.05))
    assert "Hog Rider" in wcs and "Miner" in wcs
    sp = dict(opp.spells(0.05))
    assert "Giant Snowball" in sp or "Poison" in sp
    assert 0 < opp.p_any(["Hog Rider", "Miner", "Giant"]) <= 1
    assert len(opp.likely_deck()) == 8 and len({x["round"] for x in opp.likely_deck()}) == 8
    assert opp.prior_pool() <= set(opp.probs())
    assert opp.expected_elixir() is None or 1.0 < opp.expected_elixir() < 7.0


def test_strategy_structure_and_spell_plan():
    recs, chosen, *_ = synth_log()
    d = di.parse_drafts(recs)[0]
    opp = di.OppDeck.from_draft(d)
    opp.observe({"Skeleton Army": 3})
    s = di.draft_strategy(["Fireball", "Arrows", "Balloon", "Valkyrie", "Musketeer", "Knight", "Zap", "Archers"], opp)
    assert s["plan"]["primary_wc"] == "Balloon" and s["plan"]["style"] in ("beatdown", "bridge_pressure")
    assert set(s) >= {"our", "plan", "their_threats", "spell_plan", "play_around", "hints", "confidence"}
    zap = next(x for x in s["spell_plan"] if x["spell"] == "Zap")
    assert any(t["card"] == "Skeleton Army" for t in zap["save_for"]) and zap["save"]
    assert all({"card", "p", "our_answers", "gap"} <= set(t) for t in s["their_threats"])
    json.dumps(s)                                                    # plain data
    nowc = di.draft_strategy(["Zap", "Arrows", "Archers", "Knight"], opp)
    assert nowc["plan"]["style"] == "defend_counter" and nowc["plan"]["primary_wc"] is None


def test_strategy_flags_a_gap_when_nothing_answers_a_threat():
    opp = di.OppDeck([["Golem", "Golem", "Golem"]] * 8)
    s = di.draft_strategy(["Zap", "Arrows", "Skeletons", "Ice Spirit"], opp)
    g = next(t for t in s["their_threats"] if t["card"] == "Golem")
    assert g["gap"] and g["our_answers"] == [] and "no clear answer" in g["note"]


def test_write_from_log_and_load_fresh(tmp_path):
    recs, chosen, *_ = synth_log()
    log = tmp_path / "draft_log.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in recs) + "\nnot json\n", encoding="utf-8")
    out = tmp_path / "state" / "draft_opp_deck.json"
    res = di.write_from_log(log, out)
    assert res and out.exists() and not list(out.parent.glob("*.tmp"))
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["our_deck"] == chosen and doc["wall"] == 120.0 and doc["version"] == di.VERSION
    assert doc["opponent"]["exhaustive"] is True and len(doc["opponent"]["likely_deck"]) == 8
    o = di.load_fresh(out, battle_wall=130.0)
    assert o is not None and o.p_has("Hog Rider") == pytest.approx(di.OppDeck.from_draft(di.parse_drafts(recs)[0]).p_has("Hog Rider"), abs=1e-3)
    assert di.load_fresh(out, battle_wall=120.0 + di.FRESH_S + 1) is None       # a later, unrelated match
    assert di.load_fresh(out, battle_wall=100.0) is None                         # the file is from the future of that match
    assert di.write_from_log(tmp_path / "missing.jsonl", out) is None


def test_seen_from_events_uses_names_and_types():
    ev = [{"type": "enemy_deploy", "card": "Giant"}, {"type": "enemy_deploy", "card": None, "types": ["Minions", "Skeleton Army"]},
          {"type": "enemy_deploy", "types": ["Skeleton Army"]}, {"type": "card_played", "card": "Zap"}]
    assert di.seen_from_events(ev) == {"Giant": 1, "Minions": 1, "Skeleton Army": 2}


# ------------------------------------------------------------------------------------------------ real saved drafts and matches
REAL = (ROOT / "state" / "draft_log.jsonl").exists() and (ROOT / "state" / "matches" / "index.jsonl").exists()


@pytest.mark.skipif(not REAL, reason="no saved draft log / match index")
def test_real_log_parses_into_the_known_drafts():
    ds = [d for d in di.parse_drafts(di._read_log(di.LOG_PATH)) if d["complete"] and not d["partial"]]
    assert len(ds) >= 6
    with_rows = [d for d in ds if sum(1 for r in d["rounds"] if any(r["opp_row"])) >= 4]
    assert len(with_rows) >= 3                                        # 11:25, 11:58 and 12:00 of 2026-11-27
    for d in with_rows:
        opp = di.OppDeck.from_draft(d)
        assert opp.p_pass == 0.0 and opp.evidence is False            # the logs show passed cards never reach their rows
        assert 14 <= len(opp.pool(0.0)) <= 24


@pytest.mark.skipif(not REAL, reason="no saved draft log / match index")
def test_real_matches_cards_seen_have_far_higher_probability_than_chance():
    res = di.validate()
    if len(res) < 3:
        pytest.skip("matches of the saved drafts are not on disk")
    inside = sum(len(r["seen_in_pool"]) for r in res)
    outside = sum(len(r["seen_outside"]) for r in res)
    assert inside >= 4
    assert inside >= outside * 0.5                                    # measured 2026-12-06: 5 of 11 seen names are in the pools (+1 sprite family)
    for r in res:
        if r["seen_in_pool"]:
            assert r["mean_p_seen_prior"] > 2 * r["random_baseline_p"]   # measured 0.33-0.51 against 0.078 for a random 8 of ~100
    # after the battle update the seen cards are at least as likely as before and the totals stay about 8
    d = [x for x in di.parse_drafts(di._read_log(di.LOG_PATH)) if x["complete"] and x["end"] == res[0]["draft_end"]][0]
    opp = di.OppDeck.from_draft(d)
    prior = opp.probs()
    opp.observe(res[0]["seen"])
    for c in res[0]["seen_in_pool"]:
        assert opp.p_has(c) >= prior[c] - 1e-9
    assert abs(sum(opp.probs().values()) - 8.0) < 0.3
