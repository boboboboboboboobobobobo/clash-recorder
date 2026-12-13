"""Tests for the 2026-12-07 night draft work: win-condition quality, building / curve / partner items, denial value, opponent threat
answers, pair mode and the per-card record learned from the logged matches (clash_recorder.draftlearn)."""
import json
import sys
from pathlib import Path

import pytest

from clash_recorder import draftlearn as dl
from clash_recorder import draftscore as ds

ROOT = Path(__file__).resolve().parents[1]


def _set_learned(own=None, opp=None):
    for k in [k for k in ds._C if k.startswith("c:")]:
        del ds._C[k]
    ds._C["learned"] = {"own": {ds._n(k): v for k, v in (own or {}).items()}, "opp": {ds._n(k): v for k, v in (opp or {}).items()},
                        "drafts_n": 0}


@pytest.fixture
def neutral():
    """Scorer without the learned per-card record (the data file changes whenever it is rebuilt)."""
    saved = ds._C.get("learned")
    _set_learned()
    yield _set_learned
    for k in [k for k in ds._C if k.startswith("c:")]:
        del ds._C[k]
    if saved is None:
        ds._C.pop("learned", None)
    else:
        ds._C["learned"] = saved


def _item(deck, iid, total=8):
    return next(x for x in ds.checklist(deck, total)["items"] if x[0] == iid)


# ---------------------------------------------------------------- deck completeness
def test_soft_win_condition_gets_less_credit(neutral):
    assert ds.card("Hog Rider")["real_wc"] and ds.card("Balloon")["real_wc"] and ds.card("Mortar")["real_wc"]
    assert ds.card("Prince")["wc"] and not ds.card("Prince")["real_wc"]
    assert not ds.card("P.E.K.K.A")["real_wc"] and not ds.card("Mega Knight")["real_wc"]
    hog, prince = _item(["Hog Rider"], "win_condition"), _item(["Prince"], "win_condition")
    assert hog[1] and hog[2] == ds.WC_POINTS
    assert not prince[1] and prince[2] == ds.SOFT_WC_POINTS
    assert _item(["Prince", "Hog Rider"], "win_condition")[2] == ds.WC_POINTS
    # a real win condition is taken over two stronger-looking pressure cards
    r = ds.choose_pick(["Prince", "Battle Ram", "Dark Prince"], picked=["Zap", "Archers"])
    assert r["pick"] == "Battle Ram"


def test_building_cycle_and_heavy_items(neutral):
    assert ds.card("Cannon")["def_building"] and ds.card("Inferno Tower")["def_building"]
    assert not ds.card("X-Bow")["def_building"] and not ds.card("Elixir Collector")["def_building"] and not ds.card("Goblin Drill")["def_building"]
    full = ["Hog Rider", "Fireball", "Arrows", "Musketeer", "Valkyrie", "Knight", "Archers"]
    assert _item(full + ["Cannon"], "def_building")[1] and not _item(full + ["Mini P.E.K.K.A"], "def_building")[1]
    assert _item(full + ["Skeletons"], "cycle_card")[1] and not _item(full + ["Mini P.E.K.K.A"], "cycle_card")[1]
    assert _item(["Golem", "P.E.K.K.A", "Royal Giant"], "heavy_cards")[2] == -3.0
    assert _item(["Golem", "Knight"], "heavy_cards")[2] == 0.0
    # the missing-building penalty grows as the deck fills (an open slot can still bring one)
    assert abs(_item(["Knight"], "def_building")[2]) < abs(_item(full + ["Mini P.E.K.K.A"], "def_building")[2])


def test_partner_item(neutral):
    alone = ["Graveyard", "Fireball", "Zap", "Musketeer", "Archers", "Mini P.E.K.K.A", "Cannon", "Skeletons"]
    assert _item(alone, "partners")[2] == ds.PARTNER_PENALTY
    assert _item(alone[:-1] + ["Poison"], "partners")[2] == 0.0
    assert _item(["Hog Rider", "Zap"], "partners")[1]


# ---------------------------------------------------------------- denial
def test_denial_counts_unanswered_threats_and_counters(neutral):
    ground = ["Hog Rider", "Knight", "Valkyrie", "Cannon", "Zap", "Fireball"]
    with_air = ["Hog Rider", "Musketeer", "Archers", "Cannon", "Zap", "Fireball"]
    v0, notes0 = ds.opponent_value("Balloon", ground)
    v1, _ = ds.opponent_value("Balloon", with_air)
    assert v0 > v1 and any("air threat" in n for n in notes0)
    # a counter to our win condition is worth more to the opponent than a card of the same tier that counters nothing
    vc, notes = ds.opponent_value("Cannon", ["Hog Rider", "Zap"])
    assert vc >= 1.5 and any("counter to Hog Rider" in n for n in notes)
    assert ds.opponent_value("Cannon", ["Balloon", "Zap"])[0] < vc
    assert ds.opponent_value("Mirror", ground)[0] == 0.0             # not a draft card


def test_denial_weight_and_aggregation(neutral):
    deck = ["Golem", "Baby Dragon", "Zap"]
    none = ds.deny_penalty("Bandit", ["Inferno Tower", "Bandit"], deck, split=None)[0]
    yes = ds.deny_penalty("Bandit", ["Inferno Tower", "Bandit"], deck, split=True)[0]
    pair = ds.deny_penalty("Bandit", ["Inferno Tower", "Bandit"], deck, split=None, mode="pair")[0]
    assert pair < yes < none < 0.0
    assert ds.deny_penalty("Bandit", ["Inferno Tower", "Bandit"], deck, split=False)[0] == 0.0
    assert ds.deny_penalty("Bandit", ["Inferno Tower", "Bandit"], deck, split=False, mode="pair")[0] == pair   # a pair draft needs no evidence
    # the opponent takes ONE passed card: the best counts fully, the second half
    a = ds.opponent_value("Inferno Tower", deck + ["Bandit"])[0]
    b = ds.opponent_value("Tesla", deck + ["Bandit"])[0]
    both = ds.deny_penalty("Bandit", ["Inferno Tower", "Bandit", "Tesla"], deck, split=True)[0]
    assert both == pytest.approx(-0.6 * (max(a, b) + 0.5 * min(a, b)), abs=0.002)
    # an offer that holds the same card twice passes one copy
    assert ds.deny_penalty("Freeze", ["Freeze", "Rocket", "Freeze"], [], split=True)[0] < ds.deny_penalty("Freeze", ["Freeze", "Rocket"], [], split=True)[0] + 1e-9


def test_pair_mode_denies_the_counter_to_our_win_condition(neutral):
    # 2-card draft: the Inferno Tower we leave is the opponent's and melts our Golem
    r = ds.choose_pick(["Inferno Tower", "Bandit"], picked=["Golem", "Baby Dragon", "Zap"], mode="pair")
    assert r["pick"] == "Inferno Tower"
    bandit = next(x for x in r["ranking"] if x["card"] == "Bandit")
    assert bandit["breakdown"]["deny"] <= -1.5 and any("counter to Golem" in n for n in bandit["notes"])
    # pair look-ahead draws 2-card offers
    offers = ds._rollout_offers(1, ds.pool(), 3, 4, 2)
    assert all(len(o) == 2 for seq in offers for o in seq) and all(len(seq) == 3 for seq in offers)


# ---------------------------------------------------------------- opponent rows
def test_candidate_that_answers_the_opponents_threats_gains(neutral):
    deck = ["Hog Rider", "Zap", "Valkyrie", "Cannon", "Fireball", "Skeletons"]
    rows = [["Balloon", "Lava Hound", "Minions"]]
    musk, mnotes = ds.opponent_term("Musketeer", rows, deck)
    knight, _ = ds.opponent_term("Knight", rows, deck)
    assert musk > knight and any("air threat" in n for n in mnotes)
    # less when the deck already holds two air answers
    assert ds.opponent_term("Musketeer", rows, deck + ["Archers", "Mega Minion"])[0] < musk
    assert ds.opponent_term("Musketeer", None, deck) == (0.0, [])
    assert ds._rows(["A", "B", "C", "D"]) == [["A", "B", "C"], ["D"]] and ds._rows([["A", None], []]) == [["A"]]
    r = ds.choose_pick(["Musketeer", "Knight"], picked=deck, opponent_offered=rows)
    assert r["pick"] == "Musketeer"


# ---------------------------------------------------------------- learned record
def test_learned_record_moves_scores_and_is_capped(neutral):
    base = ds.checklist(["Hog Rider", "Wizard"])["score"]
    assert _item(["Hog Rider", "Wizard"], "bot_record")[2] == 0.0
    neutral(own={"Hog Rider": 0.7, "Wizard": -0.4}, opp={"Archers": 0.6})
    assert _item(["Hog Rider", "Wizard"], "bot_record")[2] == pytest.approx(0.3)
    assert ds.checklist(["Hog Rider", "Wizard"])["score"] == pytest.approx(base + 0.3, abs=0.01)
    v_arch = ds.opponent_value("Archers", ["Knight", "Musketeer"])[0]
    neutral()
    assert ds.opponent_value("Archers", ["Knight", "Musketeer"])[0] == pytest.approx(v_arch - 0.6, abs=0.01)
    neutral(own={c: 1.0 for c in ("Hog Rider", "Knight", "Cannon", "Zap")})
    assert _item(["Hog Rider", "Knight", "Cannon", "Zap"], "bot_record")[2] == ds.LEARNED_CAP


def _match(root, pile, name, cards, enemy=(), wall=1000.0):
    d = root / pile / name
    d.mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps({"name": name, "result": pile, "wall_start": wall, "cards_played": {c: 3 for c in cards}}))
    with (d / "events.jsonl").open("w") as f:
        for c in enemy:
            for _ in range(2):
                f.write(json.dumps({"type": "enemy_deploy", "card": c}) + "\n")
        f.write(json.dumps({"type": "enemy_deploy", "card": "Seen Once"}) + "\n")


def test_draftlearn_build_and_table(tmp_path):
    m = tmp_path / "matches"
    for i in range(12):         # Hog Rider: 12 wins of 12; Wizard: 0 of 12; Knight in every match
        _match(m, "win", f"w{i}", ["Hog Rider", "Knight"], ["Bomber"], wall=1000.0 + i)
        _match(m, "loss", f"l{i}", ["Wizard", "Knight"], ["Archers"], wall=2000.0 + i)
    _match(m, "win", "rare", ["Fireball", "Knight"], wall=3000.0)
    _match(m, "loss", "tiny", ["Zap"], wall=3100.0)             # 3 plays: below MIN_PLAYS, not counted
    (m / "win" / "broken").mkdir()
    log = tmp_path / "draft_log.jsonl"
    log.write_text("\n".join(json.dumps(x) for x in [
        {"wall": 1990.0, "event": "draft_complete", "deck": ["Wizard", "Knight"]},              # binds to l0 (starts 10 s later): a loss
        {"wall": 2990.0, "event": "draft_complete", "partial": True, "deck": ["Fireball"]},     # partial: ignored
        {"wall": 9000.0, "event": "draft_complete", "deck": ["Zap"]}]) + "\nnot json\n")        # no match after it
    doc = dl.build(m, log)
    assert doc["matches_used"] == 25 and doc["base_win_rate"] == pytest.approx(13 / 25, abs=0.001)
    own, opp = doc["own"], doc["opp"]
    assert own["Hog Rider"] == {"n": 12, "wins": 12, "adj": own["Hog Rider"]["adj"]} and 0 < own["Hog Rider"]["adj"] <= dl.CAP
    assert own["Wizard"]["adj"] < 0 and abs(own["Knight"]["adj"]) < 0.01
    assert own["Fireball"]["n"] == 1 and own["Fireball"]["adj"] == 0.0 and "Zap" not in own      # below MIN_N: no adjustment
    # shrinkage: 12 of 12 is far from a full +GAIN * (1 - base)
    assert own["Hog Rider"]["adj"] < dl.GAIN * (1 - doc["base_win_rate"]) * 0.5
    assert opp["Archers"]["threat"] > 0 > opp["Bomber"]["threat"] and "Seen Once" not in opp
    d = doc["drafts"]
    assert d["n"] == 1 and d["losses"] == 1 and d["wins"] == 0 and not d["enough_to_fit"] and d["rows"][0]["match"] == "l0"
    out = dl.save(doc, tmp_path / "learned.json")
    t = dl.table(out)
    assert t["own"]["hogrider"] == own["Hog Rider"]["adj"] and t["opp"]["archers"] == opp["Archers"]["threat"] and t["drafts_n"] == 1
    assert dl.table(tmp_path / "missing.json") == {"own": {}, "opp": {}, "drafts_n": 0}
    (tmp_path / "bad.json").write_text("{nope")
    assert dl.table(tmp_path / "bad.json")["own"] == {}


def test_real_learned_file_is_small_and_honest():
    p = ROOT / "data" / "draft_learned.json"
    if not p.exists():
        pytest.skip("data/draft_learned.json not built")
    doc = json.loads(p.read_text(encoding="utf-8"))
    assert all(abs(v["adj"]) <= dl.CAP and (v["adj"] == 0.0 or v["n"] >= dl.MIN_N) for v in doc["own"].values())
    assert all(abs(v["threat"]) <= dl.CAP and (v["threat"] == 0.0 or v["n"] >= dl.MIN_N) for v in doc["opp"].values())
    assert doc["drafts"]["enough_to_fit"] == (doc["drafts"]["n"] >= dl.MIN_DRAFTS_TO_FIT)


# ---------------------------------------------------------------- offline advice command
def test_draft_mode_advise_prints_a_ranking(capsys, neutral):
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import draft_mode
    finally:
        sys.path.pop(0)
    assert draft_mode.advise("Inferno Tower, Bandit", "Golem,Baby Dragon,Zap", pair=True) == 0
    out = capsys.readouterr().out
    assert out.startswith("pick: Inferno Tower") and "counter to Golem" in out
    assert draft_mode.advise("") == 2
