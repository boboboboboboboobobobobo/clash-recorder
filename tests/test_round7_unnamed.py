"""Round 7 (run 20261126-203539 m1): an unnamed hand was never played, a threat at the tower held even at 10 elixir, the stale-elixir guard fired right after
plays, a slot whose first match failed was never matched again, and the red strip above the enemy king read 'king bar, empty'."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import play  # noqa: E402
from clash_recorder import handart as H  # noqa: E402
from clash_recorder import towers as T  # noqa: E402
from clash_recorder.tracker import vote_name  # noqa: E402
from test_play import FakeBackend, KB, WIN  # noqa: E402

LEFT_X = advise.LANE_X["left"]


def hand_state(elixir, hand, enemies=(), t=100.0, towers=None):
    return {"status": "ok", "in_match": True, "match": 1, "t": t, "elixir": elixir, "window": WIN, "hand": hand,
            "towers": towers or {"enemy_left": 1.0, "enemy_right": 1.0, "your_left": 1.0, "your_right": 1.0},
            "enemy_units": [{"team": "enemy", "x": x, "y": y, "hp": 1.0, "type": ty} for x, y, ty in enemies], "opponent": {"elixir_high": 8}}


def unnamed(*costs):
    return [{"slot": i, "state": "card", "card": None, "cost": c} for i, c in enumerate(costs)]


def run(s, mem=None):
    return advise.advise(s, KB, 1.0, mem if mem is not None else {})


# ---------------------------------------------------------------------------------------------------- advise: unnamed slots
def test_a_whole_unnamed_hand_is_played_at_the_cap_cheapest_first():
    out = run(hand_state(10.0, unnamed(6, 5, 3, 4)))
    assert out["action"] == "play" and out["slot"] == 2 and out["cost"] == 3 and out["card"] is None
    assert out["rule"] == "generic_unnamed" and "cap" in out["why"]
    assert out["to_ref"][1] < advise.MY_TOWER_Y                      # in our half, in front of the tower row


def test_unknown_cost_is_assumed_and_slots_rotate():
    mem = {}
    hand = unnamed(None, None, None, None)
    a = run(hand_state(10.0, hand, t=100.0), mem)
    assert a["action"] == "play" and a["cost"] == advise.GENERIC_COST_UNKNOWN and a["cost_assumed"]
    b = run(hand_state(10.0, hand, t=104.0), mem)                       # same costs: the slot tried longest ago goes next
    assert b["action"] == "play" and b["slot"] != a["slot"]


def test_an_unnamed_card_is_not_played_when_unaffordable_or_when_nothing_is_idle_below_the_cap():
    assert run(hand_state(10.0, unnamed(None, None, None, None), t=100.0), {"last_play_t": 100.0})["action"] == "play"
    assert run(hand_state(4.0, unnamed(6, 7, 5, 6)))["action"] == "hold"
    assert run(hand_state(6.0, unnamed(3, 4, 5, 6)), {"last_play_t": 99.0})["action"] == "hold"     # not at the cap, not idle for 8 s


def test_idle_for_eight_seconds_plays_an_unnamed_card_with_three_elixir_spare():
    mem = {"last_play_t": 90.0}
    out = run(hand_state(7.0, unnamed(3, 4, 5, 6), t=100.0), mem)
    assert out["action"] == "play" and out["slot"] == 0 and out["rule"] == "generic_unnamed" and "idle" in out["why"]
    assert mem["last_play_t"] == 100.0
    assert run(hand_state(5.0, unnamed(3, 4, 5, 6), t=100.0), {"last_play_t": 90.0})["action"] == "hold"    # 5 - 3 < 3 spare


def test_unnamed_card_defends_a_threat_at_the_tower_behind_the_tower():
    s = hand_state(6.0, unnamed(None, 5, 4, 6), enemies=[(LEFT_X, 500, None), (LEFT_X + 20, 505, None)], towers={"your_left": 0.34, "your_right": 1.0})
    out = run(s)
    assert out["action"] == "play" and out["lane"] == "left" and out["rule"] == "generic_unnamed"
    assert out["to_ref"][1] > advise.MY_TOWER_Y - 5 and abs(out["to_ref"][0] - LEFT_X) < 80       # behind / beside our left tower


def test_threat_at_the_cap_never_holds_with_named_foreign_cards_in_hand():
    """The recorded hand (Rocket, Prince, Mega Minion, Mother Witch) at 10 elixir with units at our left tower: the old advisor said 'nothing affordable'."""
    hand = [{"slot": i, "state": "card", "card": n, "cost": c} for i, (n, c) in enumerate([("Rocket", 6), ("Prince", 5), ("Mega Minion", 3), ("Mother Witch", 4)])]
    s = hand_state(10.0, hand, enemies=[(162, 439, None), (200, 466, None), (187, 462, None)], towers={"your_left": None, "your_right": 0.79})
    out = run(s)
    # round 17 (cl_sensible): cardlogic's ranked defender (Mother Witch, splash against 3 units) now answers before the generic net's cheapest troop;
    # either way a troop in the left lane, never the Rocket
    assert out["action"] == "play" and out["card"] in ("Mega Minion", "Mother Witch") and out["lane"] == "left", out.get("why")


def test_generic_defence_does_not_stack_on_one_group():
    mem = {}
    s = hand_state(10.0, unnamed(3, 3, 3, 3), enemies=[(LEFT_X, 500, None), (LEFT_X + 10, 505, None)], t=50.0)
    assert run(s, mem)["action"] == "play"
    s2 = hand_state(7.0, unnamed(None, 3, 3, 3), enemies=[(LEFT_X, 500, None), (LEFT_X + 10, 505, None)], t=51.0)
    again = run(s2, mem)
    assert again["action"] == "hold" and "waiting" in again["why"]


def test_named_hands_of_the_old_rules_are_unchanged():
    s = hand_state(6.0, [{"slot": i, "state": "card", "card": n} for i, n in enumerate(["Knight", "Archers", "Mini P.E.K.K.A", "Arrows"])],
                   enemies=[(412, 420, "Giant")])
    out = run(s)
    assert out["action"] == "play" and out["card"] and out.get("rule") not in ("generic_unnamed", "generic_troop")


def test_the_recorded_match_does_not_idle_at_ten_elixir_with_an_unnamed_hand():
    m = ROOT / "state" / "matches" / "unknown" / "20261126-203539_m1"
    if not (m / "timeline.jsonl").exists():
        pytest.skip("recorded match not on disk")
    rows = [json.loads(x) for x in (m / "timeline.jsonl").read_text().splitlines()]
    units = {}
    for x in (m / "units.jsonl").read_text().splitlines():
        d = json.loads(x)
        units[d["t"]] = d["units"]
    mem, plays = {}, 0
    for r in rows:
        if r["t"] < 27.5 or r["elixir"] < 9.9:
            continue
        us = [u for u in units.get(r["t"], []) if u["team"] == "enemy"]
        s = hand_state(10.0, unnamed(6, 5, 3, 4), enemies=[(u["x"], u["y"], u.get("type")) for u in us], t=r["t"], towers=r["towers"])
        plays += run(s, mem)["action"] == "play"
    assert plays >= 3                                                   # before the fix: 0 plays in the 7 s the match had left


# ---------------------------------------------------------------------------------------------------- executor
def make(root=1):
    log = []
    ex = play.Executor(KB, FakeBackend(), "training", False, log.append, lambda: root)
    ex.deck_path = None
    return ex, log


def tick(ex, st, now):
    return ex.tick(dict(st, wall=100.0 + now), now=now, wall=100.1 + now)


def test_executor_drags_an_unnamed_card():
    ex, log = make()
    out = tick(ex, hand_state(10.0, unnamed(3, 4, 5, 6)), 10.0)
    assert out["result"] == "played" and len(ex.backend.drags) == 1
    assert log[0]["plays"][0]["card"] is None and ex.pending[0]["card"] is None


def test_stale_guard_ignores_a_flat_read_right_after_plays():
    ex, log = make()
    tick(ex, hand_state(7.08, unnamed(9, 9, 9, 9)), 10.0)                        # first sight
    ex.last_batch_t = 10.0                                                       # a play just happened
    for dt in (1.0, 2.0, 3.2, 4.4, 5.0):
        tick(ex, hand_state(7.08, unnamed(9, 9, 9, 9)), 10.0 + dt)
        assert not ex.stale, dt                                                  # 203539_m1: flagged at 3.2 s after a spend
    assert not any(e["event"] == "stale_elixir" for e in log)


def test_stale_guard_flags_two_elixir_ticks_and_still_plays_on_the_frozen_value_minus_own_plays():
    ex, log = make()
    ex.last_batch_t = -1e9
    for i in range(8):
        tick(ex, hand_state(8.1, unnamed(9, 9, 9, 9)), 10.0 + i)
    assert ex.stale and any(e["event"] == "stale_elixir" and e["frozen_s"] >= 5.6 for e in log)
    ex.memory["last_play_t"] = 50.0                                              # idle long enough for the generic rule
    out = tick(ex, hand_state(8.1, unnamed(3, 4, 5, 6), t=100.0), 18.0)           # affordable at the frozen value: played, not skipped
    assert out["result"] == "played" and ex.stale_spent == 3
    ex.pending = []
    ex.last_batch_t = 18.0
    out2 = tick(ex, hand_state(8.1, unnamed(6, 7, 8, 9)), 21.0)                  # 8.1 - 3 = 5.1: nothing costing 6+ is planned
    assert out2["result"] == "hold"
    tick(ex, hand_state(9.3, unnamed(9, 9, 9, 9)), 22.0)
    assert not ex.stale and ex.stale_spent == 0.0


def test_stale_guard_uses_the_double_elixir_tick_length():
    ex, _ = make()
    ex.last_batch_t = -1e9
    for i in range(4):
        tick(ex, hand_state(6.0, unnamed(9, 9, 9, 9), t=150.0), 10.0 + i)
    assert ex.stale                                                              # 3 s frozen in double elixir = two ticks


# ---------------------------------------------------------------------------------------------------- hand naming
class FakeArt:
    """identify() fails for the first answers (None), then names the card; counts the matches."""
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def identify(self, crop):
        self.calls += 1
        n = self.answers.pop(0) if self.answers else "Mega Minion"
        return (n, 0.95, 0.5, 3) if n else (None, 0.3, 0.0, None)

    def identify_next_crop(self, crop):
        return None, 0.0, 0.0, None

    def cost_of(self, name):
        return 3


def test_an_unnamed_steady_slot_is_retried_rate_limited_until_it_is_named():
    now = {"t": 0.0}
    art = FakeArt([None, None, None])
    namer = H.HandNamer(art, 4, threaded=False)
    namer.clock = lambda: now["t"]
    crop = (np.random.RandomState(1).rand(139, 110, 3) * 255).astype(np.uint8)
    assert namer.name_for(0, crop) == (None, None) and art.calls == 1
    now["t"] = 0.2
    assert namer.name_for(0, crop) == (None, None) and art.calls == 1         # too soon: no new match
    now["t"] = 0.5
    namer.name_for(0, crop)
    assert art.calls == 2                                                      # first retry after 0.4 s, still unnamed
    now["t"] = 0.9
    namer.name_for(0, crop)
    assert art.calls == 2                                                      # backoff: 0.8 s this time
    now["t"] = 1.4
    namer.name_for(0, crop)
    assert art.calls == 3                                                      # second retry, still unnamed
    now["t"] = 3.2
    namer.name_for(0, crop)
    assert art.calls == 4                                                      # third retry names it ...
    assert namer.name_for(0, crop) == ("Mega Minion", 3)                       # ... and the next frame sees the name
    now["t"] = 30.0
    namer.name_for(0, crop)
    assert art.calls == 4 and namer.stats["retries"] == 3                      # a named slot is never matched again


def test_a_different_picture_resets_the_retry_clock():
    now = {"t": 0.0}
    art = FakeArt([None, "Prince"])
    namer = H.HandNamer(art, 4, threaded=False)
    namer.clock = lambda: now["t"]
    rs = np.random.RandomState(2)
    c1 = (rs.rand(139, 110, 3) * 255).astype(np.uint8)
    c2 = (rs.rand(139, 110, 3) * 255).astype(np.uint8)
    namer.name_for(0, c1)
    now["t"] = 0.1
    assert namer.name_for(0, c2)[0] == "Prince"                                # a new card: matched at once, not after the backoff


def test_vote_adopts_a_name_after_two_agreeing_frames_but_not_one():
    h = [None, None, None, None, "Prince"]
    assert vote_name(h, 3) is None
    h.append("Prince")
    assert vote_name(h, 3) == "Prince"                                         # two frames = 0.2 s at 10 Hz
    assert vote_name(["Prince", "Knight", "Prince", "Knight", "Prince"], 3) == "Prince"
    assert vote_name(["Prince", "Knight"], 3) is None
    assert vote_name([None] * 5, 3) is None


# ---------------------------------------------------------------------------------------------------- towers
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def test_empty_king_strip_is_unknown_not_destroyed():
    img = cv2.imread(str(ROOT / "tests" / "fixtures" / "king_false_plate_20261126-203539.jpg"))
    reads = T.read_all(img, CFG)
    assert reads["enemy_king"].present and reads["enemy_king"].frac == 0.0          # the reader still sees the strip (documented false plate)
    tr = T.TowerTracker()
    for t in (0.0, 0.5, 1.0, 5.0):
        tr.update(reads, t)
    pub = tr.publish()
    assert pub["towers"]["enemy_king"] is None and pub["towers_abs"]["enemy_king"] is None
    assert pub["towers"]["enemy_left"] == 1.0


def _king(frac, value=None):
    return T.BarRead(True, frac, None if value is None else str(value), value, 0.9 if value else 0.0, (0, 0, 70, 6), int(frac * 70), 70, [])


def test_king_that_drained_from_a_real_bar_may_read_zero():
    tr = T.TowerTracker()
    pr = {n: T.BarRead(False) for n in T.ALL}
    for t, f in ((0.0, 1.0), (1.0, 0.5), (2.0, 0.1), (3.0, 0.0)):
        tr.update({**pr, "your_king": _king(f)}, t)
    assert tr.publish()["towers"]["your_king"] == 0.0                             # seen with a bar earlier: a real empty bar
    tr2 = T.TowerTracker()
    tr2.update({**pr, "your_king": _king(0.0, 12)}, 0.0)                          # an empty bar WITH a printed number is a real, nearly dead king
    assert tr2.publish()["towers"]["your_king"] == 0.0
    tr3 = T.TowerTracker()
    tr3.update({**pr, "enemy_king": _king(0.0)}, 0.0)
    assert tr3.publish()["towers"]["enemy_king"] is None
