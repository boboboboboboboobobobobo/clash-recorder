"""Search-based decision engine: generate candidate plays, simulate the next seconds in crsim/arena.py, pick the best outcome.

    python planner.py [--state state/latest.json]          # one decision, printed as JSON in advise.py's output format

Replaces advise.py's stacked rules with: candidates (each affordable hand card x a placement set built from the situation, plus WAIT) ->
a ~9 s rollout of each on the simulated board -> an evaluation in elixir units -> the best play (or WAIT). Design: notes/planner_design.md.

Candidates (tiles; team 0 = us, bottom):
  troops     intercept in front of each threat (its predicted position after latency + deploy), ranged cards at their range on our tower side,
             kite / pull points computed from the attacker's predicted position, speed and sight (toward the centre so both towers shoot),
             beside / behind the threat; support behind our tank in its lane; the bridge of the weaker enemy lane; behind the king / princess
             for a slow build (win conditions).
  buildings  centre pull points inside a buildings-only attacker's sight and nearer than our tower.
  spells     advise.plan_spell's best-covered cluster (predict_ground + spell_travel_s + spell_radius_t) and advise.aim_tower_spell at a
             low enemy princess tower.
  WAIT       always, valued as its OPTION (2026-11-27): the best play now must beat the best play later (the same play 1.5 / 3 s later,
             or a card affordable within LATER_MAX_DEFICIT) by LATER_TOL, not just 'do nothing for 9 s'.
Opponent model: their elixir estimate and likely cards (cycle tracker hand, else seen deck, else the bot deck); when they can afford one, the
top candidates that send units to their half are re-simulated with their best reply (a counter dropped on our unit as it reaches their
half, or a spell on our clump) and scored REPLY_P worst-reply / 1 - REPLY_P no-reply. Low opponent elixir shows up as unanswered pushes.
Evaluation (elixir units): tower hp (100 hp = 1 elixir, weighted up as the tower gets low, + a crown bonus; troop damage on towers scaled
by TOWER_CAL as arena validation measured), material (bank + alive unit value, ours on their half discounted by their chance to answer,
theirs more near our towers), projected tower damage of attackers alive at the horizon, leak, and the reserve (RES_K x our average
shortfall against their bank over the first 10 s). Budget: BUDGET_MS per decision, a hard cap (stage 1, option, replies stop inside it).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import advise  # noqa: E402  (helpers and the output format; never modified from here)
from clash_recorder import tiles as T  # noqa: E402
from crsim import cards as C  # noqa: E402
from crsim import fromstate as FS  # noqa: E402
from crsim.arena import Arena, TOWER_POS, BRIDGES  # noqa: E402

HORIZON_S = 9.0
LONG_HORIZON_S = 10.0     # slow builds (behind the princess / king) need a little longer to show; 14 s for all offence lost in self-play
OFFENCE_KINDS = {"behind_princess", "behind_king"}
SCREEN_DT = 0.4           # stage 1: coarse rollout of every candidate
REFINE_DT = 0.2           # stage 2: top candidates, with opponent replies and the timing probe
TOP_K = 3
MAX_CANDIDATES = 20
BUDGET_MS = 18.0          # 2026-11-27: was 22 with p99 35 ms live-like; the cap below keeps p99 under the 25 ms budget
LATENCY_S = 0.45          # state age + drag (play.py measures ~0.4 s drags) before our card is on the board
DELAY_PROBE_S = 1.2
PLAY_MARGIN = 0.35        # a play must beat WAIT by this much (elixir units) unless elixir is leaking
LEAK_AT = 9.3
HP_PER_ELIXIR = 100.0
CROWN_BONUS = {"left": 10.0, "right": 10.0, "king": 60.0}
ALPHA_OURS = 0.75         # an alive unit of ours keeps this share of its value ...
ALPHA_OURS_ATTACK = 0.95  # ... more on their half (counter-push potential) when they cannot answer it ...
ALPHA_ANSWERED = 0.35     # ... and this much when they can (2026-11-27, weighted by p_def = their bank / 6, max 0.85)
BETA_THEIRS = 0.75
BETA_THEIRS_NEAR = 1.05   # an enemy unit near our towers is worth more than its cost to them
CONT_S = 5.0              # projected tower damage: seconds of fire after the horizon for attackers still alive and close
RESERVE_W = 0.35
BOT_DECK = list(getattr(advise, "ENEMY_DECK", ())) or ["Skeletons", "Goblins", "Bomber", "Archers", "Minions", "Tombstone", "Mini P.E.K.K.A", "Giant"]
LOW_NAME_CONF = 0.45
# round 19: buildings against building-targeting win conditions. The 9 s horizon ended before a Giant from the bridge reached the tower
# (~10.7 s at 0.75 tiles/s), so WAIT looked free and a Cage (whose pull pays off after ~9 s) lost to a Knight: replay of every logged Giant with a
# Cage in hand, the planner played it 11 of 85 times. Against a building-targeter the horizon now runs to its tower arrival + DEF_EXTRA_S.
DEF_EXTRA_S = 6.0
BWC_RESERVE_W = 1.5
PULL_PREF = 2.5            # 2026-11-27: 1.5 -> 2.5 with TOWER_CAL (calibrated push damage made a Giant's tower hits cheaper, so Archers beat
                           # the building pull: card battery bwc 75 -> 60 of 77; 2.5 restores 73). Round 19: preference (user rule, pro practice) for a building pull against a building-targeter: the sim undervalues the
                           # attacker never touching the tower (Archers and a Cannon scored within 1.6 of each other against a Hog Rider)        # elixir-units of penalty per elixir a play leaves short of the building kept for a building-targeter
DEF_MAX_H = 16.0
SAVE_MAX_DEFICIT = 2.0     # a building 2 elixir short is simulated as played when affordable ('later' candidate): best -> WAIT and save for it
# 2026-12-03: equal outcomes are common (three placements that all kill a lone Mini P.E.K.K.A with no tower damage). The tie goes to the
# placement that is safer when the model is wrong: a decoy toward the centre (both towers shoot) before a drop on the attacker's nose.
KIND_TIE = {"kite": 0.06, "ranged_behind": 0.04, "ranged_side": 0.02}
TANK_DECOY_HP = 700.0      # 2026-12-03: with no air-hitter in hand a Knight / Valkyrie in the centre still takes the Minions' hits while both towers
                           # shoot (matchup table: Minion Horde 793 hp unanswered, 0 with the decoy in the model)
BWC_PULL_KINDS = ("pull_43", "pull_inline", "pull_path")
PULL_ROW = 20.0            # the 4-3 pull tile (cols 7 / 10, row 20) and the in-line tile for fast ones (cols 3 / 14, row 20.5)

# ---- 2026-11-27 live fixes (first live A/B, run 20261127-172425: planner 1 win / 2 losses / 1 unfinished, advise 3 wins) -----------------
# The planner played each card the moment it was affordable (76-84 % of its plays left <= 0.5 elixir; mean elixir 2.4-2.9, <= 3 elixir
# 45-60 % of the time) and had nothing when the next push came (m5 55.8 s: left tower 1890 hp in 6 s at 1.1 elixir). Root causes and fixes:
# 1. WAIT was a straw man: 'do nothing for 9 s'. Any enemy unit on the board walks to our tower unopposed in that rollout, so nearly any
#    play beat it by 1-3 (median margin 1.9-3.3 live) and the play went in the moment it was affordable. WAIT now includes the option of
#    playing LATER: the best candidate re-simulated 1.5 / 3 s later and the cards that become affordable within LATER_MAX_DEFICIT; a play
#    goes in now only if it beats the best later option by LATER_TOL.
# 2. Elixir held had no value: the rollouts never let the opponent spend, so a bank was worth exactly its elixir whatever the opponent held,
#    and by the 9 s horizon regen had refilled it anyway. Reserve term (every rollout, WAIT included): RES_K x our AVERAGE shortfall over the
#    first RES_WINDOW_S of the rollout against min(RES_NEED_MAX, 1 + 0.35 x their bank), x crown risk, halved in double elixir. RES_K from the
#    archive (63 matches, 8989 one-second samples): with an enemy on our half our towers lost 391 hp in the next 10 s at 0-2 elixir vs ~200
#    at 4-6 (reserve_value).
# 3. The sim over-predicts pushes (arena validation, 727 + 431 windows: logged = 0.62 x predicted on our towers above 250 hp, 0.60 on
#    theirs): troop damage on crown towers is scaled by TOWER_CAL in the planner's arena (spells keep their exact tower damage); projected
#    damage after the horizon too.
# 4. The reply model ran only with no threat on the board and counted a reply half the time: now every play that sends units to their half is
#    re-simulated against their best affordable replies, weighted REPLY_P (bots answer 55-70 % of crossings in self-play, players more).
# 5. With no threat, a play must beat waiting by QUIET_MARGIN (1.0), not 0.35.
# 6. Latency: a hard time cap (BUDGET_MS, stage 1 stops at STAGE1_FRAC of it after MIN_SCREEN candidates; option and reply stages only
#    inside the budget).
TOWER_CAL = (0.60, 0.62)    # troop damage on crown towers in the planner's model: (our troops on their towers, theirs on ours)
# 2026-12-03: the flat factor made every SMALL push look harmless (arena validation on 113 matches, our towers: flat 0.62 bias -58 hp;
# lone Goblins on our half logged 163 hp, model 44; Minions 200 vs 72; a Giant 252 vs 147), and 'the tower handles it' was the reason
# behind 241 of 383 replayed waits that were followed by >= 150 hp lost. The rollouts now use Arena.troop_tower_soft: the first
# TOWER_SOFT free hp of troop damage on a tower in full, the rest x tail (bias +5 hp, buckets 97 -> 169, 286 -> 258, 536 -> 444,
# 1110 -> 855 logged). TOWER_CAL stays for the projected damage after the horizon.
TOWER_SOFT = ((300.0, 0.45), (300.0, 0.45))
RES_K = 3.0                 # archive calibration 1.1 (reserve_value) is the floor: it ignores crown loss and comes from advise matches that
                            # kept a reserve; honest self-play (80 matches per setting, held-out seeds): 1.1 -> broke 38 %, 2 -> 33 %, 3 -> 30 %,
                            # 4 -> 28 %, win 80-89 % throughout (within noise); 3.0 chosen
# 2026-12-03: RES_K 3 x crown risk (up to 2.5) priced one elixir of reserve like 300-750 hp of tower, so with an attacker AT our tower the
# answer scored 5-7 below waiting (replay of 70 archived matches: 129 of 348 waits that were followed by >= 150 hp lost had a predicted
# loss >= 400 hp under WAIT and still waited; 220241_m12 81 s: Giant at our bridge, 4.1 elixir, Cage -5.2 'vs waiting'). The reserve is
# kept FOR that moment: once the model itself expects our towers to lose RES_DEF_LOSS hp if we do nothing, the reserve is priced at the
# archive-calibrated floor (1.1) instead.
URGENT_ETA_S = 2.5
URGENT_RATE = 30.0          # hp / s our tower is losing right now (state hp_loss_rate)
RES_K_DEFENCE = 1.1
RES_DEF_LOSS = 150.0
RES_WINDOW_S = 10.0
RES_NEED_MAX = 4.0
RES_NEED_BASE = 1.0
RES_NEED_PER_OPP = 0.35
REPLY_P = 0.8
QUIET_MARGIN = 1.0
LATER_S = (1.5, 3.0)
LATER_TOL = 0.25
LATER_MAX_DEFICIT = 1.2     # elixir: a card this short is a 'later' candidate (simulated when affordable) and part of WAIT's value
LATER_EXT_S = 3.0           # the now / later comparison runs this much past the horizon so a delayed play has the same time to act
LATER_JITTER_S = 0.6        # a play put off lands later than planned: the next decision (0.25 s), perception lag and drag jitter. Every later
                            # option is simulated this much later than its nominal time (without it, a building against a Giant waited until
                            # it was late: card battery 'save' 51 -> 26 of 70)
MAX_LATER = 6
STAGE1_FRAC = 0.55
MIN_SCREEN = 6
THREAT_ROW = 11.0           # an enemy troop at or below this row (or within 9 tiles of our towers) is a threat: normal margin


class Cand:
    __slots__ = ("card", "slot", "cost", "x", "y", "kind", "score", "detail", "delay", "spell", "later")

    def __init__(self, card, slot, cost, x, y, kind, spell=False, later=0.0):
        self.card, self.slot, self.cost, self.x, self.y, self.kind = card, slot, cost, x, y, kind
        self.score, self.detail, self.delay, self.spell = -1e9, {}, 0.0, spell
        self.later = later          # round 19: > 0 = played this many seconds from now, when its elixir is there


# ---- helpers ---------------------------------------------------------------------------------------------------------------------------
def _clamp_own(x: float, y: float, a: Arena) -> tuple[float, float]:
    return a.clamp_deploy(0, x, y)


def _lane(x: float) -> str:
    return "left" if x < 8.5 else "right"


def predict_pos(a: Arena, e, secs: float) -> tuple[float, float]:
    """Where enemy squad e will be after `secs` if it keeps walking to its current / default target (straight line, bridge-aware)."""
    if e.speed <= 0 or e.deploy > secs:
        return e.x, e.y
    tg = e.target if (e.target is not None and e.target.hps) else a.lane_tower(e.team, e.x)
    if tg is None:
        return e.x, e.y
    x, y = e.x, e.y
    left = max(0.0, secs - max(0.0, e.deploy))
    probe = type("P", (), {})()
    for _ in range(6):
        if left <= 0:
            break
        probe.x, probe.y, probe.flying, probe.spec = x, y, e.flying, e.spec
        wx, wy = Arena._waypoint(probe, tg.x, tg.y)
        d = math.hypot(wx - x, wy - y)
        stop = (e.rng + tg.radius) if (wx, wy) == (tg.x, tg.y) else 0.0
        go = max(0.0, d - stop)
        if go <= 1e-6:
            break
        stepd = min(go, e.speed * left)
        x += (wx - x) / d * stepd
        y += (wy - y) / d * stepd
        left -= stepd / e.speed
    return x, y


def likely_enemy_cards(opp: dict) -> list[str]:
    d = (opp or {}).get("deck") or {}
    pu = d.get("plays_until") or {}
    out = [c for c, n in pu.items() if isinstance(n, (int, float)) and n <= 0 and C.card_record(c)]
    if len(out) < 2:
        order = [c for c in (d.get("order") or []) if isinstance(c, str) and C.card_record(c)]
        out += [c for c in order[:4] if c not in out]
    if len(out) < 2:
        seen = FS.opponent_deck(opp)
        out += [c for c in seen if c not in out]
    if len(out) < 2:
        out += [c for c in BOT_DECK if c not in out]
    return out[:8]


# ---- evaluation ------------------------------------------------------------------------------------------------------------------------
def evaluate(a: Arena, a0: Arena, ctx: dict) -> tuple[float, dict]:
    s = 0.0
    det = {}
    tw = 0.0
    for team, sign in ((0, -1.0), (1, 1.0)):
        for k in ("left", "right", "king"):
            e0 = a0.towers[team].get(k)
            if e0 is None:
                continue
            h0 = e0.hps[0] if e0.hps else 0.0
            h1 = a.tower_hp(team, k)
            lost = max(0.0, h0 - h1)
            if lost <= 0:
                continue
            mx = max(1.0, e0.max_hp)
            w = 1.0 + 1.5 * (1.0 - h1 / mx)
            v = lost / HP_PER_ELIXIR * w + (CROWN_BONUS[k] if h1 <= 0 else 0.0)
            tw += sign * v
            det[f"tower{team}_{k}"] = round(lost)
    s += tw
    # material: banks and alive units
    s += a.elixir[0] - a.elixir[1]
    s -= 0.5 * (a.leaked[0] - a0.leaked[0])
    ours = theirs = 0.0
    cont_us = cont_them = 0.0
    e_opp = a.elixir[1]
    e_us = a.elixir[0]
    for e in a.ents:
        if e.kind == "tower" or not e.hps:
            continue
        frac = 1.0 if len(e.hps) > 1 else max(0.15, e.hps[0] / max(1.0, e.body_hp))
        v = e.value * len(e.hps) * frac
        if e.team == 0:
            attack = e.y < 15.5
            if attack:
                # 2026-11-27: an attacker of ours on their half survives only if they do not answer it; with their bank it is answered
                # (the same p_def as its projected tower damage). Live 20261127-172425: 17 of 41 planner offence plays dealt 100 hp per
                # elixir within 14 s; the lone bridge Bomber the shadow log scored +9 kept 0.95 of its value whatever they held.
                p_def = min(0.85, e_opp / 6.0)
                ours += v * (ALPHA_OURS_ATTACK * (1.0 - p_def) + ALPHA_ANSWERED * p_def)
            else:
                ours += v * ALPHA_OURS
            tg = a.lane_tower(0, e.x)
            if tg is not None and e.dmg > 0 and e.speed > 0:
                dist = max(0.0, math.hypot(tg.x - e.x, tg.y - e.y) - tg.radius - e.rng)
                eta = dist / max(0.3, e.speed) if e.speed else 99.0
                if eta < CONT_S and (e.bonly or e.y < 15.5):
                    p_def = min(0.85, e_opp / 6.0)
                    cont_us += (e.dmg / max(0.2, e.hit_s)) * len(e.hps) * (CONT_S - eta) * (1.0 - p_def)
        else:
            our_t = min((math.hypot(t.x - e.x, t.y - e.y) for t in a.towers[0].values() if t is not None and t.hps), default=99.0)
            near = e.y > 17.0 and our_t < 9.0
            theirs += v * (BETA_THEIRS_NEAR if near else BETA_THEIRS)
            tg = a.lane_tower(1, e.x)
            if tg is not None and e.dmg > 0 and e.speed > 0 and e.y > 13.0:
                dist = max(0.0, math.hypot(tg.x - e.x, tg.y - e.y) - tg.radius - e.rng)
                eta = dist / max(0.3, e.speed)
                if eta < CONT_S:
                    p_def = min(0.85, e_us / 6.0)
                    cont_them += (e.dmg / max(0.2, e.hit_s)) * len(e.hps) * (CONT_S - eta) * (1.0 - p_def)
    s += ours - theirs
    cont = (cont_us * TOWER_CAL[0] - cont_them * TOWER_CAL[1]) / HP_PER_ELIXIR
    s += cont
    det.update(ours=round(ours, 2), theirs=round(theirs, 2), cont=round(cont, 2), towers=round(tw, 2))
    # the bank at the horizon against what they hold (fix 2): the rollout never spends their elixir, so what they hold at the horizon is the
    # push still to come; we pay RES_K per elixir short of an answer, more when a tower of ours is low
    hold = reserve_value(a, ctx.get("res_k", RES_K))
    s -= hold
    det["hold"] = round(hold, 2)
    # context terms (building kept for a building-targeter, pull preference)
    res = ctx.get("reserve_pen", 0.0)
    s -= res
    det["reserve"] = round(res, 2)
    return s, det


def _short(a: Arena) -> float:
    need = min(RES_NEED_MAX, RES_NEED_BASE + RES_NEED_PER_OPP * a.elixir[1])
    return max(0.0, need - (a.elixir[0] - min(a.elixir[0], getattr(a, "res_commit", 0.0))))


def _run(a: Arena, end: float, dt: float) -> None:
    """a.run up to time `end`, sampling our shortfall (_short) every step while inside the reserve window."""
    t0 = getattr(a, "res_t0", None)
    lim = (t0 + RES_WINDOW_S) if t0 is not None else -1.0
    end -= 1e-9
    while a.t < end and not a.over:
        a.step(dt)
        if a.t <= lim:
            a.res_sum += _short(a)
            a.res_n += 1


def reserve_value(a: Arena, res_k: float = RES_K) -> float:
    """Elixir-units of risk from holding too little while they hold elixir (fix 2): RES_K x our average shortfall (of min(RES_NEED_MAX,
    1 + 0.35 x their bank)) over the first RES_WINDOW_S of the rollout, x crown risk (the weakest princess tower), halved in double elixir.
    Calibration (archive, 63 matches, 8989 samples, enemy on our half): 391 hp lost in the next 10 s at 0-2 elixir vs ~200 at 4-6; a state
    3.5 elixir short averages ~1.75 short over those 10 s with regen, so RES_K = 1.9 / 1.75 = 1.1 per average elixir short."""
    n = getattr(a, "res_n", 0)
    if not n:
        return 0.0
    avg = a.res_sum / n
    if avg <= 0:
        return 0.0
    # crown risk: the lowest STANDING tower that is exposed (a princess tower, or the king once a princess tower fell); a fallen tower is
    # not 'zero hp at risk' (that made every play cost 2.5 x once a princess tower was down: m3 87.5 s, Arrows -17 vs waiting)
    low = 1.0
    down = False
    for k in ("left", "right"):
        e = a.towers[0].get(k)
        if e is None or not e.hps:
            down = True
        else:
            low = min(low, e.hps[0] / max(1.0, e.max_hp))
    if down:
        kg = a.towers[0].get("king")
        if kg is not None and kg.hps:
            low = min(low, kg.hps[0] / max(1.0, kg.max_hp))
    risk = 1.0 + 1.5 * (1.0 - low)
    return res_k * avg * risk * (0.5 if a.res_t0 >= 120.0 else 1.0)


# ---- the engine ------------------------------------------------------------------------------------------------------------------------
class Planner:
    def __init__(self, state: dict, kb: dict, memory: dict, budget_ms: float = BUDGET_MS):
        self.state, self.kb, self.memory = state, kb, memory
        self.budget_ms = budget_ms
        self.t0 = time.perf_counter()
        self.info: dict = {}
        self.sims = 0
        self.roll_ms = 0.5
        self.wait_arena = None

    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self.t0) * 1000.0

    def time_for(self, frac: float, n: int = 1) -> bool:
        """Is there time for n more rollouts before frac x the budget? (the slowest rollout so far is the estimate: under CPU contention
        a rollout takes several ms and a check between rollouts alone overshot the budget)"""
        return self.elapsed_ms() + n * self.roll_ms <= self.budget_ms * frac

    # hand ---------------------------------------------------------------------------------------------------------------------------
    def hand(self) -> list[dict]:
        out = []
        cards = self.kb.get("cards") or {}
        for h in self.state.get("hand") or []:
            if h.get("state") != "card":
                continue
            name = h.get("card")
            conf = h.get("name_conf")
            if name and isinstance(conf, (int, float)) and conf < LOW_NAME_CONF:
                name = None                       # low hand confidence: treat as an unnamed card of its read cost
            cost = None
            if name and not C.known(name):
                # 2026-12-03: a card the simulator has no data for (a new card, a misread name). It was skipped for good, even at 10
                # elixir; now it is an unnamed card of its cost (played only to stop a leak), and counted
                self.info["hand_unknown"] = self.info.get("hand_unknown", 0) + 1
                cost = (cards.get(name) or {}).get("cost")
                name = None
            if name:
                cost = (cards.get(name) or {}).get("cost") or C.cost(name)
            if cost is None and isinstance(h.get("cost"), (int, float)) and 1 <= h["cost"] <= 10:
                cost = float(h["cost"])
            out.append({"slot": h.get("slot"), "name": name, "cost": cost})
        return out

    # candidates -----------------------------------------------------------------------------------------------------------------------
    def threats(self, a: Arena) -> list:
        out = []
        for e in a.units(1):
            if e.y < 8.0 and not e.is_building:
                continue
            tg = a.lane_tower(1, e.x)
            dist = math.hypot(tg.x - e.x, tg.y - e.y) if tg is not None else 20.0
            eta = dist / max(0.5, e.speed) if e.speed > 0 else (0.0 if e.y > 15.5 else 99.0)
            val = e.value * len(e.hps)
            if e.is_building and e.y < 15.5:
                continue
            out.append((val / (1.0 + eta * 0.3), e))
        out.sort(key=lambda p: -p[0])
        return [e for _, e in out]

    def candidates(self, a: Arena, hand: list[dict], elixir: float) -> list[Cand]:
        cands: list[Cand] = []
        threats = self.threats(a)[:3]
        friendly = a.units(0)
        tanks = [e for e in friendly if (e.bonly or e.body_hp >= 1000) and not e.is_building and e.speed > 0]
        lane_weak = min(("left", "right"), key=lambda k: a.tower_hp(1, k) if a.towers[1].get(k) is not None else 1e9)
        enemy_units_ref = [u for u in (self.state.get("enemy_units") or []) if FS._valid(u)]
        lead0 = lead = LATENCY_S + float(self.state.get("age_s") or 0.0)
        later_cands: list[Cand] = []
        cur_later = [0.0]

        def add(c: Cand) -> None:
            if cur_later[0] > 0 and c.later <= 0:
                c.later = cur_later[0]
                c.kind += "_later"
            lst = later_cands if c.later > 0 else cands
            for o in lst:
                if o.card == c.card and abs(o.x - c.x) < 0.7 and abs(o.y - c.y) < 0.7:
                    return
            lst.append(c)

        regen = 1.4 if a.t >= 118.0 else 2.8
        bwc = [e for e in threats if e.bonly and e.speed > 0]
        for h in hand:
            name, cost, slot = h["name"], h["cost"], h["slot"]
            if cost is None:
                continue
            cur_later[0] = 0.0
            lead = lead0
            if cost > elixir + 1e-6:
                # round 19: a building a little short of elixir against a building-targeting win condition: simulated when affordable
                if name and bwc and cost - elixir <= SAVE_MAX_DEFICIT:
                    csl = C.card_spec(name, a.level_of(0, name))
                    if csl is not None and csl.kind == "building" and not csl.anywhere:
                        wait = (cost - elixir) * regen + 0.1
                        for e in bwc[:1]:
                            for x, y, kind in self._pull_tiles(a, e, csl, lead + wait):
                                add(Cand(name, slot, cost, x, y, kind + "_later", later=wait))
                        continue
                # 2026-11-27 (fix 1): any named card a little short is a 'later' candidate: part of WAIT's option value
                if not name or cost - elixir > LATER_MAX_DEFICIT:
                    continue
                cur_later[0] = (cost - elixir) * regen + 0.1 + LATER_JITTER_S
                lead = lead0 + cur_later[0]
            if not name:
                if elixir >= LEAK_AT:            # unnamed card: only played to stop a leak, behind our weaker tower
                    k = min(("left", "right"), key=lambda k: a.tower_hp(0, k) or 1e9)
                    tx, ty = TOWER_POS[0][k]
                    c = Cand(None, slot, cost, tx, ty + 2.5, "unnamed_leak")
                    add(c)
                continue
            cs = C.card_spec(name, a.level_of(0, name))
            if cs is None:
                continue
            if cs.kind == "spell":
                self._spell_cands(a, add, name, slot, cost, enemy_units_ref, lead, threats)
                continue
            u0 = cs.units[0][0]
            bonly = cs.is_wincon
            building = cs.kind == "building"
            ranged = u0.rng >= 3.5
            per_card = 0
            if cs.anywhere:
                # round 19: Miner / Goblin Drill land at their tower (the clamp to our half made them defenders on our side)
                for k in ("left", "right"):
                    tw = a.towers[1].get(k)
                    if tw is not None and tw.hps and (k == lane_weak or not threats):
                        add(Cand(name, slot, cost, tw.x + (1.0 if k == "left" else -1.0), tw.y + 2.2, "anywhere_tower"))
                if building:
                    continue
            if building:
                for e in bwc[:2]:
                    for x, y, kind in self._pull_tiles(a, e, cs, lead):
                        add(Cand(name, slot, cost, x, y, kind))
                        per_card += 1
            for e in threats:
                if per_card >= 4:
                    break
                if bonly:
                    break
                can = (u0.hits_air if e.flying else u0.hits_ground)
                if not can and not (e.flying and not building and u0.hp >= TANK_DECOY_HP and not e.bonly):
                    continue                        # 2026-12-03: buildings too (a Cannon is no answer to Minions / a Baby Dragon)
                land = lead + u0.deploy_s
                px, py = predict_pos(a, e, land)
                tg = a.lane_tower(1, e.x)
                toward = (tg.x - px, tg.y - py) if tg is not None else (0.0, 1.0)
                n = math.hypot(*toward) or 1.0
                ux, uy = toward[0] / n, toward[1] / n
                if building:
                    if e.bonly:
                        continue                    # round 19: building-targeters get _pull_tiles (sight-checked, air only for air-hitting buildings)
                    if e.speed > 0:
                        # centre pull: inside its sight, nearer to it than our tower, toward the middle
                        for row_off in (2.5, 4.5):
                            kx = 8.5 + (0.5 if px > 8.5 else -0.5)
                            ky = max(17.5, min(23.0, py + row_off))
                            x, y = _clamp_own(kx, ky, a)
                            add(Cand(name, slot, cost, x, y, "pull_centre"))
                            per_card += 1
                    continue
                if not can:
                    pass                            # a tank that cannot hit the flyer: only the decoy points below (both towers shoot)
                elif ranged:
                    d = max(2.0, u0.rng - 0.8)
                    x, y = _clamp_own(px + ux * d, py + uy * d, a)
                    add(Cand(name, slot, cost, x, y, "ranged_behind"))
                    x, y = _clamp_own(px + ux * d + (2.0 if px < 8.5 else -2.0), py + uy * (d - 1.0), a)
                    add(Cand(name, slot, cost, x, y, "ranged_side"))
                    per_card += 2
                else:
                    x, y = _clamp_own(px + ux * 1.2, py + uy * 1.2, a)
                    add(Cand(name, slot, cost, x, y, "intercept"))
                    per_card += 1
                    if e.bonly:
                        x, y = _clamp_own(px - ux * 1.0 + 1.5 * (1 if px < 8.5 else -1), py - uy * 1.0, a)
                        add(Cand(name, slot, cost, x, y, "behind_threat"))
                        per_card += 1
                # kite / pull for units that retarget onto troops: cheap or tanky decoys toward the centre, inside the attacker's sight
                if not e.bonly and e.speed > 0 and (cost <= 3 or u0.hp >= 700):
                    for frac, row_off in ((0.55, 2.0), (0.85, 3.5)):
                        kx = px + (8.5 - px) * frac
                        ky = max(17.5, min(24.0, py + row_off))
                        d = math.hypot(kx - px, ky - py)
                        lim = max(1.5, e.sight - 0.7)
                        if d > lim:
                            kx, ky = px + (kx - px) * lim / d, py + (ky - py) * lim / d
                        x, y = _clamp_own(kx, ky, a)
                        add(Cand(name, slot, cost, x, y, "kite"))
                        per_card += 1
            # offence / support
            for tk in tanks[:1]:
                if bonly:
                    break
                lane_x = BRIDGES[0] if tk.x < 8.5 else BRIDGES[1]
                if tk.y > 17.0:
                    x, y = _clamp_own(tk.x + (0.8 if tk.x < 8.5 else -0.8), tk.y + 2.0, a)
                else:
                    x, y = _clamp_own(lane_x, 17.0, a)
                add(Cand(name, slot, cost, x, y, "support_tank"))
            if bonly or u0.hp >= 1200:
                for k in ("left", "right"):
                    bx = BRIDGES[0] if k == "left" else BRIDGES[1]
                    if k == lane_weak or not threats:
                        add(Cand(name, slot, cost, *_clamp_own(bx, 17.0, a), "bridge"))
                        add(Cand(name, slot, cost, *_clamp_own(bx + (1.0 if k == "left" else -1.0), 28.5, a), "behind_princess"))
                if not threats:
                    kx = 7.5 if lane_weak == "left" else 9.5
                    add(Cand(name, slot, cost, *_clamp_own(kx, 30.0, a), "behind_king"))
            elif not threats and not building:
                bx = BRIDGES[0] if lane_weak == "left" else BRIDGES[1]
                add(Cand(name, slot, cost, *_clamp_own(bx, 17.0, a), "bridge"))
        cur_later[0] = 0.0
        return cands[:MAX_CANDIDATES] + later_cands[:MAX_LATER]

    def _pull_tiles(self, a: Arena, e, cs, lead: float) -> list:
        """Round 19: tiles where building `cs` pulls building-targeter `e` (it lands in e's sight, nearer than e's tower, before e is in range of
        it): the 4-3 tile (slow) / in line with the tower (fast), a tile on e's predicted path toward the centre. Air win conditions only for a
        building that hits air."""
        u0 = cs.units[0][0]
        if e.flying and not (u0.hits_air and u0.dmg > 0):
            return []
        px, py = predict_pos(a, e, lead + 0.5)
        tg = a.lane_tower(1, e.x)
        if tg is None:
            return []
        left = e.x < 8.5
        fast = e.speed >= 1.5
        tiles = [((3.0 if left else 14.0), PULL_ROW + 0.5, "pull_inline")] if fast else []
        tiles.append(((7.0 if left else 10.0), PULL_ROW, "pull_43"))
        tiles.append((px + (1.5 if left else -1.5), max(17.5, py + 2.0), "pull_path"))
        out = []
        dtw = math.hypot(tg.x - px, tg.y - py) - tg.radius
        if dtw <= e.rng + 0.6:
            return []                       # already at the tower: no pull
        for x, y, kind in tiles:
            x, y = _clamp_own(x, y, a)
            dd = math.hypot(x - px, y - py) - u0.radius          # the arena's targeting distance (edge to centre, tower: minus its half size)
            if dd <= e.sight - 0.3 and dd + 0.5 < dtw:
                out.append((x, y, kind))
        return out

    def _spell_cands(self, a, add, name, slot, cost, enemy_units_ref, lead, threats) -> None:
        sp0 = C.card_spec(name, a.level_of(0, name))
        if sp0 is not None and sp0.spell is not None:
            sp_ = sp0.spell
            if sp_.spawn and sp_.dmg <= 0:
                # round 19: Goblin Barrel / Graveyard go on their princess tower, never on our side
                for k in ("left", "right"):
                    tw = a.towers[1].get(k)
                    if tw is not None and tw.hps:
                        add(Cand(name, slot, cost, tw.x + (0.6 if k == "left" else -0.6), tw.y + 1.0, "spawn_spell_tower", spell=True))
                return
            if sp_.rage_s > 0 or sp_.clone:
                # Rage / Clone: on our own push (our units on their half), never on the enemy
                ours = [e for e in a.units(0) if e.y < 17.0 and e.speed > 0]
                if ours:
                    c = max(ours, key=lambda e: e.value * len(e.hps))
                    add(Cand(name, slot, cost, c.x, c.y - 0.5, "buff_own_push", spell=True))
                return
            if sp_.dmg <= 0 and sp_.stun_s <= 0 and sp_.pull <= 0:
                return                          # Mirror and other no-effect spells: not planned
            util = sp_.stun_s >= 1.0 or sp_.pull > 0                # Freeze / Tornado / Vines: set-up spells
        else:
            util = False

        def worth(x: float, y: float) -> bool:
            """Round 19: a set-up spell (Freeze, Tornado, Vines) only on enemies worth 1.5 x its cost (not a lone Knight)."""
            if not util:
                return True
            r = sp0.spell.radius
            v = sum(e.value * len(e.hps) for e in a.units(1) if math.hypot(e.x - x, e.y - y) <= r + e.spread)
            return v >= 1.5 * cost
        add0 = add

        def add(c):                                                 # noqa: F811 - the filtered add for this spell
            if worth(c.x, c.y):
                add0(c)
        if enemy_units_ref:
            try:
                ps = advise.plan_spell(name, enemy_units_ref, self.kb.get("cards") or {}, lead)
            except Exception:       # noqa: BLE001
                ps = None
            if ps is not None:
                x, y = T.ref_to_tile(ps["x"], ps["y"])
                add(Cand(name, slot, cost, x, y, "spell_cluster", spell=True))
        # simulated clusters (they include the rebuilt swarm bodies)
        sp = C.card_spec(name, a.level_of(0, name))
        if sp is None or sp.spell is None:
            return
        for e in threats[:2]:
            if e.flying and not sp.spell.hits_air:
                continue
            kx, ky = TOWER_POS[0]["king"]
            travel = math.hypot(e.x - kx, e.y - ky) / sp.spell.speed if sp.spell.speed else sp.spell.delay
            x, y = predict_pos(a, e, lead + travel)
            add(Cand(name, slot, cost, x, y, "spell_threat", spell=True))
        # a low enemy princess tower inside one spell's tower damage
        dmg_t = sp.spell.dmg * sp.spell.tower_frac
        for k in ("left", "right"):
            e = a.towers[1].get(k)
            if e is not None and e.hps and e.hps[0] <= dmg_t * 1.05 and dmg_t > 0:
                try:
                    aim = advise.aim_tower_spell(name, k, [u for u in enemy_units_ref], lead, self.kb.get("cards") or {})
                    x, y = T.ref_to_tile(aim["x"], aim["y"])
                except Exception:   # noqa: BLE001
                    x, y = e.x, e.y
                add(Cand(name, slot, cost, x, y, "spell_tower", spell=True))

    # simulation ------------------------------------------------------------------------------------------------------------------------
    def rollout(self, base: Arena, c: Optional[Cand], dt: float, horizon: float = HORIZON_S, reply: Optional[tuple] = None,
                delay: float = 0.0) -> Arena:
        t_start = time.perf_counter()
        a = self._rollout(base, c, dt, horizon, reply, delay)
        self.roll_ms = max(self.roll_ms, (time.perf_counter() - t_start) * 1000.0)
        return a

    def _rollout(self, base: Arena, c: Optional[Cand], dt: float, horizon: float, reply: Optional[tuple], delay: float) -> Arena:
        a = base.clone()
        a.res_t0, a.res_sum, a.res_n = base.t, 0.0, 0         # fix 2: our bank against theirs, sampled every step of the first RES_WINDOW_S
        self.sims += 1
        end = base.t + horizon
        if c is not None and c.card and c.later > 0:
            # round 19: wait for its elixir, then play it. The elixir earmarked for it is not reserve while we wait (else putting a play off
            # always looks safer: the bank is fuller in the first seconds of the window)
            a.res_commit = c.cost
            _run(a, base.t + c.later, dt)
            a.res_commit = 0.0
            a.deploy_card(0, c.card, c.x, c.y, delay=LATENCY_S + delay, pay=True, clamp=not c.spell)
            _run(a, end, dt)
            return a
        if c is not None and c.card:
            a.deploy_card(0, c.card, c.x, c.y, delay=LATENCY_S + delay, pay=True, clamp=not c.spell)
        elif c is not None and not c.card:      # unnamed card: a generic medium troop of its cost
            a.elixir[0] -= c.cost
            spec = C.generic_unit({"hp_class": "medium"}, value=c.cost)
            a.pending.append((a.t + LATENCY_S, "unit", (0, spec, c.x, c.y, 1, None)))
        if reply is None:
            _run(a, end, dt)
            return a
        t_rep, card, rx, ry = reply
        _run(a, t_rep, dt)
        a.deploy_card(1, card, rx, ry, pay=True)
        _run(a, end, dt)
        return a

    def reply_options(self, a_mid: Arena, c: Cand, likely: list[str]) -> list[tuple]:
        """Their best replies to our candidate: (time, card, x, y), at most 2."""
        if c is None or not c.card:
            return []
        e_opp = a_mid.elixir[1]
        ours = [e for e in a_mid.units(0) if e.y < 17.5]
        if not ours:
            return []
        tgt = max(ours, key=lambda e: e.value * len(e.hps))
        opts = []
        for card in likely:
            cs = C.card_spec(card, a_mid.level_of(1, card))
            if cs is None or cs.cost > e_opp + 1e-6:
                continue
            if cs.kind == "spell":
                if cs.spell.dmg <= 0:
                    continue
                cl = sum(e.value * len(e.hps) for e in ours if math.hypot(e.x - tgt.x, e.y - tgt.y) <= cs.spell.radius)
                if cl < cs.cost * 0.8:
                    continue
                score = cl - cs.cost
                opts.append((score, (a_mid.t, card, tgt.x, tgt.y)))
                continue
            u = cs.units[0][0]
            if u.bonly or not (u.hits_air if tgt.flying else u.hits_ground):
                if cs.kind != "building":
                    continue
            dps = C.total_dps(cs)
            hp = C.total_hp(cs)
            score = math.sqrt(max(1.0, dps * hp)) / max(1.0, cs.cost) / 30.0
            ry = min(14.0, max(tgt.y - 2.5, 1.0))
            opts.append((score, (a_mid.t, card, tgt.x, ry)))
        opts.sort(key=lambda p: -p[0])
        return [o for _, o in opts[:2]]

    # decision ---------------------------------------------------------------------------------------------------------------------------
    def threat_near(self, a: Arena) -> bool:
        """An enemy troop at or below THREAT_ROW, or anything within 9 tiles of a tower of ours: the normal PLAY_MARGIN applies (else
        QUIET_MARGIN)."""
        for e in a.units(1):
            if e.is_building and e.y < 15.5:
                continue
            if e.y >= THREAT_ROW:
                return True
            for t in a.towers[0].values():
                if t is not None and t.hps and math.hypot(t.x - e.x, t.y - e.y) <= 9.0:
                    return True
        return False

    def urgent(self, a: Arena, wait_loss: float) -> bool:
        """2026-12-03: no more 'this play scores better 1.5 / 3 s later' once an attacker is about to hit (within URGENT_ETA_S of its
        attack position on a tower of ours) or a tower of ours is already losing hp, and the model expects a loss if we do nothing. Putting a
        good answer off is only right while the attacker is still far: the model's positions are 0.1-0.5 s old, half the attackers are
        untyped, and a put-off play was put off again at the next decision (replay: 47 of 102 waits with a predicted loss >= 400 hp that
        were followed by >= 150 hp lost were 'later' holds)."""
        if wait_loss < RES_DEF_LOSS:
            return False
        rates = self.state.get("hp_loss_rate") or {}
        if any(isinstance(rates.get(k), (int, float)) and rates[k] >= URGENT_RATE for k in ("your_left", "your_right", "your_king")):
            return True
        for e in a.units(1):
            if e.is_building or e.speed <= 0 or e.dmg <= 0:
                continue
            tg = a.lane_tower(1, e.x)
            if tg is None:
                continue
            d = math.hypot(tg.x - e.x, tg.y - e.y) - tg.radius - e.rng - e.radius
            if d / max(0.3, e.speed) <= URGENT_ETA_S and e.y > 15.5:
                return True
        return False

    def decide(self) -> tuple[Optional[Cand], dict]:
        """Every candidate is scored as its MARGIN over doing nothing, simulated with the same step and horizon (offence plays use the longer
        LONG_HORIZON_S). A play goes in only if (2026-11-27) it also beats WAIT's option value: the best play LATER (the same play 1.5 / 3 s
        later, or a card that is affordable within LATER_MAX_DEFICIT) by LATER_TOL, and its own margin is >= PLAY_MARGIN (QUIET_MARGIN with no
        threat near)."""
        st = self.state
        base = FS.build_arena(st, memory=self.memory, info=self.info)
        base.troop_tower_soft = list(TOWER_SOFT)                      # fix 3 (2026-12-03: soft): calibrated push damage
        elixir = float(st.get("elixir") or 0.0)
        hand = self.hand()
        cands = self.candidates(base, hand, elixir)
        opp = st.get("opponent") or {}
        likely = likely_enemy_cards(opp)
        e_opp = base.elixir[1]
        near = self.threat_near(base)
        base_ctx = {"reserve_pen": 0.0, "res_k": RES_K}
        waits: dict = {}

        def wait_score(dt: float, h: float) -> float:
            k = (dt, h)
            if k not in waits:
                waits[k] = evaluate(self.rollout(base, None, dt, horizon=h), base, base_ctx)[0]
            return waits[k]

        def_h = HORIZON_S
        for e in self.threats(base):
            if e.bonly and e.speed > 0:
                tg = base.lane_tower(1, e.x)
                if tg is not None:
                    eta = max(0.0, math.hypot(tg.x - e.x, tg.y - e.y) - tg.radius - e.rng) / e.speed
                    def_h = max(def_h, min(DEF_MAX_H, eta + DEF_EXTRA_S))

        def horizon(c: Cand) -> float:
            if c.kind.replace("_later", "") in OFFENCE_KINDS:
                return LONG_HORIZON_S
            return def_h

        # 2026-12-03: what doing nothing costs our towers in the model decides how the reserve is priced (RES_K_DEFENCE)
        self.wait_arena = self.rollout(base, None, SCREEN_DT, horizon=def_h)
        wait_loss = sum(max(0.0, base.tower_hp(0, k) - self.wait_arena.tower_hp(0, k)) for k in ("left", "right", "king"))
        if wait_loss >= RES_DEF_LOSS:
            base_ctx["res_k"] = RES_K_DEFENCE
        waits[(SCREEN_DT, def_h)] = evaluate(self.wait_arena, base, base_ctx)[0]

        # round 19: a building-targeting win condition is on the board and a building is in hand: a play that leaves less than the building
        # costs (counting the elixir that comes in before the win condition reaches our side) pays for it (BWC_RESERVE_W per missing elixir)
        regen = 1.4 if base.t >= 118.0 else 2.8
        bld_costs = []
        for h_ in hand:
            if h_["name"] and h_["cost"]:
                cs_ = C.card_spec(h_["name"], base.level_of(0, h_["name"]))
                if cs_ is not None and cs_.kind == "building" and not cs_.anywhere:
                    bld_costs.append(h_["cost"])
        bwc_eta = [max(0.0, (15.5 - e.y) / e.speed) for e in base.units(1) if e.bonly and e.speed > 0 and e.y < 22.0]
        # 2026-12-03: only while a pull is still possible (a pull tile now or once the building is affordable). Without this the penalty
        # stayed on every other card after the Giant had walked past the pull tiles: 224313_m2 43 s, Giant 5 tiles from our tower, 4.1
        # elixir, Mini P.E.K.K.A +4.5 better than waiting scored +0.19 (5.85 of 'keep 4 for the Cage') and nothing was played
        has_pull = any(c.kind.startswith(BWC_PULL_KINDS) for c in cands)
        bwc_need = (min(bld_costs), min(bwc_eta)) if (bld_costs and bwc_eta and has_pull) else None

        def bwc_pen(c: Cand) -> float:
            if bwc_need is None or c.card is None or c.later > 0:
                return 0.0
            cs_ = C.card_spec(c.card, base.level_of(0, c.card))
            if cs_ is not None and cs_.kind == "building":
                return 0.0
            need, eta = bwc_need
            return BWC_RESERVE_W * max(0.0, need - (elixir - c.cost + eta / regen))

        def ctx_for(c: Cand) -> dict:
            # 2026-12-03: the pull preference is for a building against a BUILDING-TARGETER (pull_43 / pull_inline / pull_path). It was also
            # given to pull_centre (a building as a decoy for any troop), which made the Cannon the answer to everything, Minion Horde and
            # Baby Dragon included (matchup table: 15 of 27 enemy cards answered with the Cannon first)
            pen = bwc_pen(c) - (PULL_PREF if c.kind.startswith(BWC_PULL_KINDS) else 0.0)
            return base_ctx if pen == 0 else {"reserve_pen": pen, "res_k": base_ctx["res_k"]}

        # stage 1: every candidate (now and later), coarse; stops at STAGE1_FRAC of the budget once MIN_SCREEN are scored
        scored = []
        for c in cands:
            if len(scored) >= MIN_SCREEN and not self.time_for(STAGE1_FRAC):
                break
            h = horizon(c)
            a = self.rollout(base, c, SCREEN_DT, horizon=h)
            sc, c.detail = evaluate(a, base, ctx_for(c))
            c.score = sc - wait_score(SCREEN_DT, h)
            scored.append(c)
        scored.sort(key=lambda c: -(c.score + KIND_TIE.get(c.kind, 0.0)))
        now = [c for c in scored if c.later <= 0]
        later = [c for c in scored if c.later > 0]
        top = now[:TOP_K]
        leak = elixir >= LEAK_AT
        meta = {"cands": len(cands), "scored": len(scored), "perception": dict(self.info), "likely": likely[:4], "opp_elixir": round(e_opp, 1),
                "near": near}
        meta["wait_loss"] = round(wait_loss)       # what the model expects our towers to lose if we do nothing (compare with the logged loss)
        if not top:
            meta["why_wait"] = ("saving for " + later[0].card) if later and later[0].score > 0 else "nothing beats waiting"
            meta["sims"] = self.sims
            return None, meta

        # WAIT's option value (fix 1): the best stage-1 play now vs the best later option, both from the same coarse rollouts; for the best
        # play now, the same play 1.5 / 3 s later, compared over horizon + LATER_EXT_S so the delayed one has the same time to act
        b1 = top[0]
        opt_later, opt_why = 0.0, None
        if later and later[0].score > 0:
            opt_later, opt_why = later[0].score - b1.score, f"saving for {later[0].card} ({later[0].kind}, {later[0].later:.1f} s)"
        delay_gain = None
        if b1.card and self.time_for(0.85, 3):
            hx = horizon(b1) + LATER_EXT_S
            s_now = evaluate(self.rollout(base, b1, SCREEN_DT, horizon=hx), base, ctx_for(b1))[0]
            best_d = None
            for d in LATER_S:
                if not self.time_for(0.85):
                    break
                cd = Cand(b1.card, b1.slot, b1.cost, b1.x, b1.y, b1.kind, spell=b1.spell, later=d + LATER_JITTER_S)
                sd = evaluate(self.rollout(base, cd, SCREEN_DT, horizon=hx), base, ctx_for(b1))[0]
                if best_d is None or sd > best_d[0]:
                    best_d = (sd, d)
            if best_d is not None:
                delay_gain = best_d[0] - s_now
                if delay_gain > opt_later:
                    opt_later, opt_why = delay_gain, f"{b1.card} ({b1.kind}) scores {delay_gain:+.2f} better {best_d[1]:.1f} s later"
        meta["later_gain"] = round(opt_later, 2)

        # stage 2: finer rollout and the opponent's replies (fix 4: every play that sends units to their half, weight REPLY_P)
        for c in top:
            if not self.time_for(0.9, 2 if (REFINE_DT, horizon(c)) in waits else 4):     # a REFINE_DT rollout ~ 2 coarse ones
                break
            h = horizon(c)
            w = wait_score(REFINE_DT, h)
            a = self.rollout(base, c, REFINE_DT, horizon=h)
            s_now, det = evaluate(a, base, ctx_for(c))
            reps = []
            if not c.spell and c.card and self.time_for(0.9, 3):
                mid = self.rollout(base, c, SCREEN_DT, horizon=4.0)
                reps = self.reply_options(mid, c, likely)
            if reps:
                worst = None
                for r in reps:
                    if not self.time_for(1.0, 2):
                        break
                    ar = self.rollout(base, c, REFINE_DT, horizon=h, reply=r)
                    sr, _ = evaluate(ar, base, ctx_for(c))
                    if worst is None or sr < worst:
                        worst = sr
                        det["reply"] = r[1]
                if worst is not None:
                    s_now = (1.0 - REPLY_P) * s_now + REPLY_P * worst
            c.score, c.detail = s_now - w, det
        top.sort(key=lambda c: -(c.score + KIND_TIE.get(c.kind, 0.0)))
        best = top[0]
        meta.update(sims=self.sims, top=[(c.card, c.kind, round(c.x, 1), round(c.y, 1), round(c.score, 2)) for c in top])
        if (REFINE_DT, HORIZON_S) in waits:
            meta["wait"] = round(waits[(REFINE_DT, HORIZON_S)], 2)
        margin = best.score
        need = PLAY_MARGIN if near else QUIET_MARGIN
        urgent = self.urgent(base, wait_loss)
        meta["urgent"] = urgent
        if leak:
            if margin > -1.5:
                meta["margin"] = round(margin, 2)
                return best, meta
        if opt_later > LATER_TOL and opt_why and not leak and not (urgent and margin >= need):
            meta["why_wait"] = opt_why
            return None, meta
        if margin < need:
            meta["why_wait"] = f"best play {best.card} ({best.kind}) only {margin:+.2f} vs waiting (needs {need:.2f}" + \
                (", no threat near)" if not near else ")")
            return None, meta
        meta["margin"] = round(margin, 2)
        return best, meta


# ---- advise.py-compatible output -------------------------------------------------------------------------------------------------------
def _play_dict(c: Cand, state: dict, frame_scale: float, meta: dict) -> dict:
    win = state.get("window") or {"left": 0, "top": 0, "width": advise.REF_W, "height": advise.REF_H}
    tx, ty = T.tile_to_ref(c.x, c.y)
    lane = _lane(c.x)
    d = c.detail
    why = (f"planner: {c.card or 'unnamed card'} {c.kind} at tile ({c.x:.1f},{c.y:.1f}), {c.score:+.2f} better than waiting"
           f" (towers {d.get('towers', 0):+.1f}, units ours {d.get('ours', 0):.1f} / theirs {d.get('theirs', 0):.1f}"
           + (f", their reply {d['reply']}" if d.get("reply") else "") + ")")
    return {"action": "play", "slot": c.slot, "card": c.card, "cost": c.cost, "lane": lane,
            "from_frame": advise.to_frame(advise.SLOT_CENTERS_X[c.slot], advise.SLOT_Y, win, frame_scale),
            "to_frame": advise.to_frame(tx, ty, win, frame_scale), "to_ref": [round(tx), round(ty)], "why": why, "rule": "planner",
            "generic": c.card is None}


def plan(state: dict, kb: dict, frame_scale: float = 1.0, memory: Optional[dict] = None, budget_ms: float = BUDGET_MS) -> dict:
    """advise.advise()'s contract: {'action': 'play'|'wait', ...first play..., 'plan': [plays], 'why'}; never raises."""
    memory = memory if memory is not None else {}
    t0 = time.perf_counter()
    try:
        if state.get("status") != "ok":
            return {"action": "wait", "why": f"recorder status is {state.get('status')}", "engine": "planner"}
        if not state.get("in_match"):
            return {"action": "wait", "why": "not in a battle", "engine": "planner"}
        if state.get("elixir") is None or len(state.get("hand") or []) < 4 or not state.get("window"):
            return {"action": "wait", "why": "hand or elixir unknown for this frame", "engine": "planner"}
        p = Planner(state, kb, memory, budget_ms)
        best, meta = p.decide()
        ms = round((time.perf_counter() - t0) * 1000, 1)
        meta["ms"] = ms
        memory["planner_last"] = meta
        if best is None:
            return {"action": "wait", "why": "planner: " + meta.get("why_wait", "nothing beats waiting"), "engine": "planner", "planner": meta}
        play = _play_dict(best, state, frame_scale, meta)
        pend = [x for x in memory.get("planner_pending") or [] if float(state.get("t") or 0) - x[0] < 3.0]
        if best.card and not best.spell:
            pend.append((float(state.get("t") or 0.0), best.card, best.x, best.y))
        memory["planner_pending"] = pend
        out = dict(play)
        out["plan"] = [play]
        out["elixir"] = round(float(state["elixir"]), 1)
        out["elixir_after_plan"] = round(float(state["elixir"]) - (best.cost or 0), 1)
        out["opponent_est"] = (state.get("opponent") or {}).get("elixir_est")
        out["engine"] = "planner"
        out["planner"] = meta
        return out
    except Exception as exc:        # noqa: BLE001 - the live bot must never die in the planner
        return {"action": "wait", "why": f"planner error {exc!r}", "engine": "planner", "planner_error": repr(exc)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", type=Path, default=ROOT / "state" / "latest.json")
    ap.add_argument("--cards", type=Path, default=ROOT / "cards.json")
    a = ap.parse_args()
    state = json.loads(a.state.read_text(encoding="utf-8"))
    kb = json.loads(a.cards.read_text(encoding="utf-8"))
    print(json.dumps(plan(state, kb, 1.0, {}), default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
