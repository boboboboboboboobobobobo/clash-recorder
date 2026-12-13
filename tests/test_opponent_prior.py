"""Draft prior in OpponentModel (optional): an ambiguous sprite is named by the likely card; no prior = old behaviour; hooks never raise."""
import json

from clash_recorder import cards, draft_intel as di
from clash_recorder.opponent import OpponentModel, resolve_family

KB = cards.load()
ROWS = [["Giant Snowball", "Hog Rider", "Barbarian Barrel"], ["Fireball", "Ice Wizard", "Spear Goblins"], ["Goblin Machine", "Mortar", "Giant"],
        ["Goblin Barrel", "Cannon", "Giant"], ["Poison", "Lightning", "Mega Knight"], ["Tombstone", "Bomber", "Princess"],
        ["Miner", "Wizard", "Baby Dragon"], ["Flying Machine", "Mega Minion", "Skeleton Army"]]


def deck(rows=ROWS):
    return di.OppDeck(rows)


def u(x, y, ty=None):
    return {"x": x, "y": y, "type": ty, "stale": False}


def play_one(m, ty):
    for k in range(4):
        m.update(0.3 * k + 20.0, [u(200, 300 + 6 * k, ty)])
    for k in range(40):
        m.update(21.5 + 0.25 * k, [])
    return m.deploys


def test_resolve_family_prefers_the_likely_card_and_ignores_no_prior():
    assert resolve_family("Skeletons", 3, None) == "Skeletons"
    assert resolve_family("Skeletons", 3, None, deck()) == "Skeleton Army"       # Skeletons is in no row of a fully read draft
    assert resolve_family("Skeleton Army", 3, None, deck()) == "Skeleton Army"
    assert resolve_family("Hog Rider", 1, None, deck()) == "Hog Rider"          # not in a family
    assert resolve_family("Skeletons", 3, {"Skeletons", "Skeleton Army"}, deck()) == "Skeleton Army"


def test_prior_failure_keeps_the_typed_name():
    class Bad:
        def is_impossible(self, c):
            raise RuntimeError

    assert resolve_family("Skeletons", 3, None, Bad()) == "Skeletons"


def test_model_names_the_likely_card_when_typing_is_ambiguous():
    a, b = OpponentModel(KB), OpponentModel(KB)
    b.prior = deck()
    da, db = play_one(a, "Skeletons"), play_one(b, "Skeletons")
    assert db and db[0].get("card") == "Skeleton Army"
    assert da and da[0].get("card") != "Skeleton Army"
    assert b._prior_seen.get("Skeleton Army") == 1 and b.prior.seen.get("Skeleton Army") == 1


def test_no_prior_is_identical():
    a, b = OpponentModel(KB), OpponentModel(KB)
    b.prior = None
    for m in (a, b):
        play_one(m, "Skeletons")
    assert a.snapshot() == b.snapshot()
    assert set(a.snapshot()) == set(b.snapshot())


def test_draft_complete_writes_the_opponent_deck(tmp_path, monkeypatch):
    from clash_recorder import draftflow as df
    recs, *_ = di_log()
    log = tmp_path / "draft_log.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in recs), encoding="utf-8")
    monkeypatch.setattr(df, "LOG_PATH", log)
    r = df.DraftRunner.__new__(df.DraftRunner)
    r.picked, r.offers_log, r.deck_path = list(recs[-1]["deck"]), [], tmp_path / "draft_deck.json"
    r.log = lambda rec: None
    r.split_evidence = lambda: None
    r._finish("done")
    assert (tmp_path / "draft_opp_deck.json").exists()
    # a failing hook does not break the finish
    monkeypatch.setattr(di, "write_from_log", lambda *a, **k: 1 / 0)
    assert r._finish("done")["result"] == "done"


def test_dry_run_or_no_deck_path_writes_nothing(tmp_path, monkeypatch):
    from clash_recorder import draftflow as df
    monkeypatch.setattr(di, "write_from_log", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called")))
    r = df.DraftRunner.__new__(df.DraftRunner)
    r.picked, r.offers_log, r.deck_path = ["Zap"], [], None
    r.log = lambda rec: None
    r.split_evidence = lambda: None
    assert r._finish("x")["result"] == "done"


def di_log():
    from tests.test_draft_intel import synth_log
    return synth_log()
