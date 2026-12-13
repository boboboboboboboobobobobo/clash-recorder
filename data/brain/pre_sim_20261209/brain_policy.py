"""Learned play policy: scores every candidate option of brain_options (HOLD included) and returns the pick. No rule code decides.

    pick = brain_policy.pick(state, kb)        # None (hold) or {"card", "cost", "x", "y", "slot", "spot", "score"}; raises without weights
    ranked = brain_policy.rank(state, kb)      # every option with its scores, best first

Score of an option = imitation/AWR logit (a net taught to reproduce advise.advise on replayed archive states, then fine-tuned with
advantage-weighted outcome labels: net tower damage 12-20 s, match result, newest run weighted up) + beta * predicted advantage over holding
(an outcome net on the logged plays) + hold_bias on HOLD. beta and hold_bias come from tools/train_policy.py (held-out choice).
Per-option inputs: brain_feats.features (board + play), the option's spot kind, and two learned experts where they apply: brain_defense
(predicted tower damage of the push with this answer minus with no answer) and brain_push (win-condition push vs hold).
Weights: data/brain/policy.npz. Candidates come from brain_options, which only lists cards in hand that the current elixir pays for.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import numpy as np

import brain_feats as bf
import brain_options as bo

ROOT = Path(__file__).resolve().parent
WEIGHTS = ROOT / "data" / "brain" / "policy.npz"
VERSION = 1
SPOTS = ("bridge_left", "bridge_right", "front_left", "front_right", "behind_left", "behind_right", "king_left", "king_right", "kite_centre",
         "pull_left", "pull_right", "building_left", "building_right", "on_enemy_left", "on_enemy_right", "pocket_left", "pocket_right",
         "clump", "top_unit", "tower_left", "tower_right")
N_EXPERT = 5
N_MEM = 16
N_FEATS = bf.N_FEATS + len(SPOTS) + 1 + N_EXPERT + N_MEM
VERSION = 2
DOUBLE_S = 118.0
DEAD_S = 15.0
DEAD_BONUS = float(__import__("os").environ.get("POLICY_DEAD_BONUS", "0"))
DEAD_COL = bf.N_FEATS + 22 + N_EXPERT + 12
# Extended inputs (2026-12-07 "longh"): N_NEW more columns appended at the END of each option row (tower finishing, elixir after the play vs
# the opponent and the push on our side, push timing per lane). Used only by weights saved with n_feats == N_FEATS_X; weights with the old
# n_feats keep the old vector exactly (gated by input size), so old and new weights both load.
N_NEW = 21
N_FEATS_X = N_FEATS + N_NEW
PRINCESS_HP_DEFAULT = 2352.0       # the recorder's towers_max reading in the archives (used only when a frame carries no absolute hp)
SPELL_TD_FILES = (ROOT / "data" / "brain" / "spell_tower_dmg.json", ROOT / "data" / "brain" / "candidate" / "spell_tower_dmg.json")
_SPELL_TD: dict = {}


def spell_tower_dmg(card: Optional[str], kb: Optional[dict]) -> float:
    """Measured tower damage per cast (data/brain/spell_tower_dmg.json, else the candidate copy), else the card table's value."""
    if "_loaded" not in _SPELL_TD:
        _SPELL_TD["_loaded"] = True
        for p in SPELL_TD_FILES:
            try:
                import json
                _SPELL_TD.update({k: float(v) for k, v in json.loads(p.read_text(encoding="utf-8")).items() if not k.startswith("_")})
                break
            except (OSError, ValueError):
                continue
    return _SPELL_TD.get(card, bf.card_info(card, kb)["tower_dmg"])
_NETS: dict = {}


class Tracker:
    """Memory the rules keep and a single state does not show, built from the stream of states (replay or live): seconds each hand slot's
    card has sat there, seconds since our last play (a slot changed), elixir 5 s ago, seconds since the enemy last deployed (the
    opponent model's deploy count went up), cards we played this match, the lane of the last enemy push onto our half."""

    def __init__(self):
        self.slot: dict = {}
        self.last_play = None
        self.el: list = []
        self.deploys = None
        self.last_deploy = None
        self.played = 0
        self.push_lane = None
        self.t = 0.0

    def update(self, state: dict) -> None:
        t = float(state.get("t") or 0.0)
        self.t = t
        for i, h in enumerate(state.get("hand") or []):
            if not isinstance(h, dict):
                continue
            s = h.get("slot", i)
            c = h.get("card") if h.get("state", "card") == "card" else None
            prev = self.slot.get(s)
            if prev is None or prev[0] != c:
                if prev is not None and prev[0] is not None:
                    self.last_play = t
                    self.played += 1
                self.slot[s] = (c, t)
        el = state.get("elixir")
        if isinstance(el, (int, float)):
            self.el = [(a, b) for a, b in self.el if t - a <= 6.0] + [(t, float(el))]
        opp = state.get("opponent") if isinstance(state.get("opponent"), dict) else {}
        n = opp.get("deploys_seen")
        if isinstance(n, int):
            if self.deploys is not None and n > self.deploys:
                self.last_deploy = t
            self.deploys = n
        deep = [u for u in state.get("enemy_units") or [] if isinstance(u, dict) and isinstance(u.get("y"), (int, float))
                and isinstance(u.get("x"), (int, float)) and u["y"] >= 440.0 and not u.get("stale")]
        if deep:
            self.push_lane = bf.lane_of(float(max(deep, key=lambda u: u["y"])["x"]))

    def snapshot(self, state: dict) -> dict:
        t = self.t
        ages = {}
        for s, (c, t0) in self.slot.items():
            if c is not None:
                ages[c] = max(ages.get(c, 0.0), t - t0)
        el5 = next((b for a, b in self.el if t - a <= 5.5), None)
        opp = state.get("opponent") if isinstance(state.get("opponent"), dict) else {}
        gt = state.get("game_t") if isinstance(state.get("game_t"), (int, float)) else t
        return {"ages": ages, "since_play": min(30.0, t - self.last_play) if self.last_play is not None else 30.0,
                "el5": el5, "opp_el": opp.get("elixir_est"), "since_dep": min(30.0, t - self.last_deploy) if self.last_deploy is not None else 30.0,
                "played": self.played, "push_lane": self.push_lane, "gt": float(gt or 0.0), "elixir": state.get("elixir")}


def mem_vec(mem: Optional[dict], o: Optional[dict]) -> list:
    v = [0.0] * N_MEM
    if not mem:
        return v
    hold = o is None
    gt = mem.get("gt", 0.0)
    ph = [gt < 60.0, 60.0 <= gt < DOUBLE_S, gt >= DOUBLE_S]
    el = bf._f(mem.get("elixir"), 0.0)
    v[0] = mem["since_play"] / 30.0
    v[1] = (el - bf._f(mem.get("el5"), el)) / 5.0
    v[2] = bf._f(mem.get("opp_el"), 5.0) / 10.0
    v[3] = mem["since_dep"] / 30.0
    v[4] = min(mem.get("played", 0), 40) / 40.0
    for k in range(3):
        v[5 + k] = float(ph[k]) * (1.0 if hold else 0.0)       # per-phase hold bias, learned
        v[8 + k] = float(ph[k]) * (0.0 if hold else 1.0)
    if not hold:
        age = mem["ages"].get(o.get("card"), 0.0)
        v[11] = min(age, 60.0) / 30.0
        v[12] = 1.0 if age >= DEAD_S else 0.0                   # the card has sat in hand (affordable now) for 15 s or more: cycle it
        v[13] = 1.0 if mem.get("push_lane") and bf.lane_of(float(o["x"])) == mem["push_lane"] else 0.0
        v[14] = v[12] * (1.0 if el >= 9.0 else 0.0)
        v[15] = mem["since_play"] / 30.0 * v[12]
    return v


# ---- experts ------------------------------------------------------------------------------------------------------------------------------
def _pseudo_state(frame: dict) -> dict:
    us = frame.get("units") or []
    return {"enemy_units": [u for u in us if u.get("team") == "enemy"], "friendly_units": [u for u in us if u.get("team") == "friendly"],
            "towers": frame.get("towers") or {}, "game_t": frame.get("t"), "t": frame.get("t"), "elixir": frame.get("elixir"),
            "opp_elixir": frame.get("opp_elixir"), "opp_spent": frame.get("opp_spent")}


class Experts:
    """brain_defense / brain_push scores for the options of one frame; zeros where a model is missing or does not apply."""

    def __init__(self, frame: dict, kb: Optional[dict]):
        self.frame, self.kb = frame, kb
        self.ps = _pseudo_state(frame)
        self.hold_def: dict = {}
        self.dm = self.pm = None
        self.push_hold = None
        try:
            import brain_defense as bdf
            self.bdf, self.dm = bdf, bdf.load()
        except Exception:      # noqa: BLE001
            self.dm = None
        try:
            import brain_push as bpu
            self.bpu, self.pm = bpu, bpu.load()
            if self.pm is not None:
                self.push_hold = float(self.pm.predict(bpu.features(frame, None, kb))[0][0])
        except Exception:      # noqa: BLE001
            self.pm = None

    def _def(self, cand: Optional[dict], lane: str) -> Optional[dict]:
        try:
            return self.bdf.score(self.ps, self.kb, cand, lane=lane, model=self.dm)
        except Exception:      # noqa: BLE001
            return None

    def vec(self, o: Optional[dict]) -> list:
        out = [0.0] * N_EXPERT
        if o is None:
            return out
        if self.dm is not None:
            lane = bf.lane_of(float(o["x"]))
            if lane not in self.hold_def:
                self.hold_def[lane] = self._def(None, lane)
            h = self.hold_def[lane]
            if h is not None:
                s = self._def({"card": o["card"], "x": o["x"], "y": o["y"]}, lane)
                if s is not None:
                    out[0] = 1.0
                    out[1] = (s["dmg"] - h["dmg"]) / 1000.0
                    out[2] = (s["trade"] - h["trade"]) / 10.0
        if self.pm is not None and self.push_hold is not None:
            try:
                if self.bpu.is_wc(o.get("card"), self.kb):
                    p = float(self.pm.predict(self.bpu.features(self.frame, {"card": o["card"], "x": o["x"], "y": o["y"], "support": None},
                                                                 self.kb))[0][0])
                    out[3], out[4] = 1.0, p - self.push_hold
            except Exception:  # noqa: BLE001
                pass
        return out


def spot_vec(o: Optional[dict]) -> list:
    v = [0.0] * (len(SPOTS) + 1)
    if o is None:
        v[-1] = 1.0
        return v
    s = str(o.get("spot") or "")
    if s.startswith("pocket_"):
        s = "pocket_" + s.split("_")[1]
    if s in SPOTS:
        v[SPOTS.index(s)] = 1.0
    return v


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def new_ctx(frame: dict, kb: Optional[dict]) -> dict:
    """Play-independent part of the extended inputs, once per frame: enemy princess hp in absolute terms, the affordable spells in hand and
    their tower damage, enemy value / count on our side, the front enemy per lane."""
    tw, ab = frame.get("towers") or {}, frame.get("towers_abs") or {}
    mx = _num((frame.get("towers_max") or {}).get("enemy_princess")) or PRINCESS_HP_DEFAULT
    src = frame.get("towers_src") or {}
    hp = {}
    for ln in ("left", "right"):
        a, f = _num(ab.get("enemy_" + ln)), _num(tw.get("enemy_" + ln))
        h = a if a is not None else (f * mx if f is not None else mx)
        hp[ln] = 0.0 if src.get("enemy_" + ln) == "destroyed" else max(h, 0.0)      # destroyed = 0 hp (no finishing value)
    el = bf._f(frame.get("elixir"), 5.0)
    spells = []
    for h in frame.get("hand") or []:
        if not isinstance(h, dict):
            continue
        info = bf.card_info(h.get("card"), kb)
        cost = bf._f(h.get("cost"), bf._f(info["cost"], 0.0))
        td = spell_tower_dmg(h.get("card"), kb) if info["kind"] == "spell" else 0.0
        if td > 0 and 0 < cost <= el:
            spells.append(td)
    alive = [v for v in hp.values() if v > 0]
    low = min(alive) if alive else 0.0
    foes = [u for u in frame.get("units") or [] if u.get("team") == "enemy"]
    val = lambda u: bf.unit_value(u.get("type"), kb) * min(max(bf._f(u.get("hp"), 1.0), 0.1), 1.0)
    ours = [u for u in foes if u["y"] >= bf.RIVER_Y]
    front, lane_val = {}, {}
    for ln in ("left", "right"):
        lu = [u for u in foes if bf.lane_of(u["x"]) == ln]
        front[ln] = max((u["y"] for u in lu), default=None)
        lane_val[ln] = sum(val(u) for u in lu if u["y"] >= bf.RIVER_Y - 4 * bf.TILE_PX)
    return {"hp": hp, "low": low, "alive": len(alive), "kill_hand": 1.0 if alive and any(d >= low for d in spells) else 0.0, "el": el,
            "opp": bf._f(frame.get("opp_elixir"), el), "side_val": sum(val(u) for u in ours), "side_n": float(len(ours)),
            "front": front, "lane_val": lane_val, "hold_lane": "left" if bf.presence(frame, "left") >= bf.presence(frame, "right") else "right"}


def new_vec(ctx: dict, o: Optional[dict], kb: Optional[dict]) -> list:
    """N_NEW learnable inputs of one option (facts, no decisions): does this spell reach an enemy princess tower, its hp in hp, would this
    cast finish it, casts needed; elixir after the play against the opponent's estimate and the enemy elixir already on our side; the front
    enemy of the option's lane in tiles to the bridge / to our tower and the drop's distance behind it."""
    v = [0.0] * N_NEW
    cost, spell, x, y = 0.0, False, None, None
    if o is not None:
        info = bf.card_info(o.get("card"), kb)
        cost = bf._f(o.get("cost"), bf._f(info["cost"], 0.0))
        spell = info["kind"] == "spell"
        x, y = bf._f(o.get("x"), bf.CENTRE_X), bf._f(o.get("y"), bf.TOWER_Y)
        if spell:
            ln = bf.lane_of(x)
            tx, ty = bf.OWN_TOWER_XY[ln]
            d = math.hypot(x - tx, y - bf.mirror_y(ty)) / bf.TILE_PX
            hp = ctx["hp"][ln]
            td = spell_tower_dmg(o.get("card"), kb)
            on_tower = d <= max(info["radius"], 1.0) + 1.5
            if on_tower and hp <= 0:
                v[20] = 1.0                       # aimed at a destroyed tower (rubble)
            if hp > 0 and on_tower:
                v[0] = 1.0
                v[1] = hp / 3000.0
                v[2] = 1.0 if td > 0 and td >= hp else 0.0
                v[3] = min(math.ceil(hp / td), 5) / 5.0 if td > 0 else 1.0
            v[4] = td / 500.0
    v[5] = ctx["low"] / 3000.0
    v[6] = ctx["kill_hand"]
    v[7] = ctx["alive"] / 2.0
    after = ctx["el"] - cost
    v[8] = after / 10.0
    v[9] = ctx["opp"] / 10.0
    v[10] = (ctx["opp"] - after) / 10.0
    sv = min(ctx["side_val"], 20.0) / 10.0
    v[11] = sv
    v[12] = min(ctx["side_n"], 8.0) / 8.0
    v[13] = sv * (1.0 - max(min(after, 10.0), 0.0) / 10.0)
    v[14] = v[0] * sv
    ln = bf.lane_of(x) if x is not None else ctx["hold_lane"]
    v[15] = min(ctx["lane_val"][ln], 20.0) / 10.0
    fy = ctx["front"][ln]
    if fy is None:
        v[16], v[17], v[18] = 1.5, 1.0, 0.0
    else:
        tx, ty = bf.OWN_TOWER_XY[ln]
        v[16] = max(min((bf.RIVER_Y - fy) / bf.TILE_PX / 10.0, 1.5), -1.5)
        v[17] = min(max(ty - fy, 0.0) / bf.TILE_PX, 20.0) / 20.0
        if y is not None:
            v[18] = max(min((y - fy) / bf.TILE_PX / 10.0, 1.5), -1.5)
    if o is not None and not spell and y is not None and y >= bf.RIVER_Y:
        v[19] = 1.0 - v[17] if fy is not None else 0.0
    return v


# ---- card knowledge (2026-12-07 night): N_CARD more columns after the extended tail, used only by weights with n_feats == N_FEATS_XC --------
N_CARD = 24
N_FEATS_XC = N_FEATS_X + N_CARD
REF_LEVEL = 4.0                    # data/account_levels.json enemy_level_default (enemy levels are not read yet)
_CSTAT: dict = {}
_LEVELS: dict = {}


def _levels() -> dict:
    if "_l" not in _LEVELS:
        _LEVELS["_l"] = {}
        try:
            import json
            d = json.loads((ROOT / "data" / "account_levels.json").read_text(encoding="utf-8"))
            _LEVELS["_l"] = {k: float(v) for k, v in (d.get("levels") or {}).items() if isinstance(v, (int, float))}
            _LEVELS["enemy"] = float(d.get("enemy_level_default") or REF_LEVEL)
        except (OSError, ValueError):
            pass
    return _LEVELS["_l"]


def card_stats(card: Optional[str], kb: Optional[dict], level: Optional[float] = None) -> dict:
    """Numbers of one card from cardlogic.profile / cards.json (hp and damage per unit scaled ~10 % per level from REF_LEVEL)."""
    key = (card, level)
    if key in _CSTAT:
        return _CSTAT[key]
    p = bf._profile(card)
    info = bf.card_info(card, kb)
    g = lambda a, d: bf._f(getattr(p, a, None), d) if p is not None else d
    lv = level if level is not None else _LEVELS.get("enemy", REF_LEVEL)
    sc = 1.1 ** (lv - REF_LEVEL)
    hs = max(g("hit_speed", 1.2), 0.3)
    kind = info["kind"]
    s = {"kind": kind, "cost": bf._f(info["cost"], 3.0), "hp": g("hp", 0.0 if kind == "spell" else 600.0) * sc,
         "dmg": g("dmg", 100.0) * sc, "dps": (g("dmg", 100.0) / hs) * sc if kind != "spell" else 0.0, "range": g("range", 1.0),
         "speed": g("speed", 1.0), "count": max(g("count", 1.0), 1.0), "splash": bool(getattr(p, "splash", False)) or kind == "spell",
         "air": bool(getattr(p, "flying", False)), "hits_air": info["hits_air"], "hits_ground": info["hits_ground"],
         "bonly": info["buildings_only"], "radius": info["radius"], "level": lv}
    _CSTAT[key] = s
    return s


def card_ctx(frame: dict, kb: Optional[dict]) -> list:
    """Enemy units on the board with their absolute hp / dps from the card data (once per frame)."""
    _levels()
    out = []
    for u in frame.get("units") or []:
        if u.get("team") != "enemy" or not isinstance(u.get("x"), (int, float)) or not isinstance(u.get("y"), (int, float)):
            continue
        s = card_stats(u.get("type"), kb, bf._f(u.get("level"), None) if u.get("level") is not None else None)
        frac = min(max(bf._f(u.get("hp"), 1.0), 0.05), 1.0)
        hp = s["hp"] * frac if s["hp"] > 0 else 300.0
        out.append({"x": float(u["x"]), "y": float(u["y"]), "hp": hp, "dps": s["dps"], "air": s["air"], "bonly": s["bonly"],
                    "hits_air": s["hits_air"], "swarm": s["count"] >= 3 or s["hp"] <= 400.0, "val": bf.unit_value(u.get("type"), kb) * frac})
    return out


def card_vec(cctx: list, o: Optional[dict], kb: Optional[dict]) -> list:
    """N_CARD facts of the option's card and its matchup against the enemy units near the drop (no decisions; the net weighs them)."""
    v = [0.0] * N_CARD
    if o is None:
        return v
    s = card_stats(o.get("card"), kb, _levels().get(o.get("card"), REF_LEVEL))
    spell, bld = s["kind"] == "spell", s["kind"] == "building"
    n = s["count"]
    v[0] = min(s["hp"] * n, 8000.0) / 4000.0
    v[1] = min(s["dps"] * n, 1500.0) / 600.0
    v[2] = min(s["range"], 12.0) / 7.0
    v[3], v[4], v[5], v[6] = float(s["hits_air"]), float(s["hits_ground"]), float(s["bonly"]), float(s["splash"])
    v[7] = min(s["speed"], 3.0) / 2.0
    v[8] = min(n, 15.0) / 15.0
    v[9] = s["cost"] / 10.0
    v[10] = (s["level"] - REF_LEVEL) / 4.0
    v[11], v[12], v[13] = float(spell), float(bld), float(s["air"])
    x, y = bf._f(o.get("x"), bf.CENTRE_X), bf._f(o.get("y"), bf.TOWER_Y)
    rad = (max(s["radius"], 1.0) + 0.5) if spell else 6.0
    near = [u for u in cctx if math.hypot(u["x"] - x, u["y"] - y) / bf.TILE_PX <= rad]
    can = [u for u in near if (u["air"] and s["hits_air"]) or (not u["air"] and s["hits_ground"])] if not s["bonly"] else []
    air = [u for u in near if u["air"]]
    sw = [u for u in near if u["swarm"]]
    v[14] = min(len(air), 5) / 5.0
    v[15] = min(len(near) - len(air), 8) / 8.0
    v[16] = min(len(sw), 10) / 10.0
    v[17] = v[6] * v[16]
    v[18] = (0.0 if s["splash"] or spell else 1.0) * v[16]
    av = min(sum(u["val"] for u in air), 20.0) / 10.0
    v[19] = av * float(s["hits_air"])
    v[20] = av * float(not s["hits_air"] and not spell)
    if spell:
        kill = [u for u in near if u["hp"] <= s["dmg"]]
        v[22] = min(sum(u["val"] for u in kill), 20.0) / 10.0
        v[21] = min(len(kill), 8) / 8.0
    elif can:
        eff = s["dps"] * n * (min(len(can), 4) if s["splash"] else 1.0)
        t_us = sum(u["hp"] for u in can) / max(eff, 1.0)
        threat = sum(u["dps"] for u in near if (u["hits_air"] or not s["air"]) and not u["bonly"]) or 1.0
        t_them = s["hp"] * n / threat
        v[21] = max(min(math.log((t_them + 1.0) / (t_us + 1.0)), 3.0), -3.0) / 3.0
        v[22] = min(threat * t_us / max(s["hp"] * n, 1.0), 2.0) / 2.0          # share of our hp lost while we kill them
    v[23] = min(sum(u["val"] for u in (near if spell else can)) / max(s["cost"], 1.0), 6.0) / 3.0
    return v


def frame_of(state: dict) -> dict:
    """bf.frame_from_state plus the absolute tower hp the extended inputs read (extra keys only; brain_feats ignores them)."""
    fr = bf.frame_from_state(state)
    fr["towers_abs"] = state.get("towers_abs") or state.get("tower_hp_abs") or {}
    fr["towers_max"] = state.get("towers_max") or {}
    fr["towers_src"] = state.get("towers_src") or {}
    return fr


def option_matrix(frame: dict, opts: list, kb: Optional[dict], experts: bool = True, mem: Optional[dict] = None,
                  extended: bool = False, cards: bool = False) -> np.ndarray:
    board = bf.board(frame, kb)
    ex = Experts(frame, kb) if experts else None
    ctx = new_ctx(frame, kb) if extended else None
    cctx = card_ctx(frame, kb) if cards else None
    rows = []
    for o in opts:
        e = ex.vec(o) if ex is not None else [0.0] * N_EXPERT
        tail = (new_vec(ctx, o, kb) if extended else []) + (card_vec(cctx, o, kb) if cards else [])
        rows.append(np.concatenate([bf.features(frame, o, kb, board), np.asarray(spot_vec(o) + e + mem_vec(mem, o) + tail, np.float32)]))
    return np.stack(rows).astype(np.float32)


def q_input(X: np.ndarray, n_q: int) -> np.ndarray:
    """The outcome net's columns: brain_feats.features, plus the extended tail when the net was trained with it."""
    if n_q in (bf.N_FEATS + N_NEW, bf.N_FEATS + N_NEW + N_CARD):
        return np.concatenate([X[:, :bf.N_FEATS], X[:, N_FEATS:N_FEATS + n_q - bf.N_FEATS]], axis=1)
    return X[:, :bf.N_FEATS]


# ---- nets ---------------------------------------------------------------------------------------------------------------------------------
def forward(layers: list, x: np.ndarray) -> np.ndarray:
    for i, (w, b) in enumerate(layers):
        x = x @ w + b
        if i < len(layers) - 1:
            x = np.maximum(x, 0.0)
    return x


def _layers(d, prefix: str) -> list:
    out = []
    while "%sw%d" % (prefix, len(out)) in d.files:
        out.append((d["%sw%d" % (prefix, len(out))], d["%sb%d" % (prefix, len(out))]))
    return out


def load(path: Path = WEIGHTS) -> Optional[dict]:
    key = str(path)
    if key not in _NETS:
        try:
            d = np.load(path, allow_pickle=False)
            nf = int(d["n_feats"])
            ok = int(d["version"]) == VERSION and nf in (N_FEATS, N_FEATS_X, N_FEATS_XC) and int(d["bf_version"]) == bf.VERSION
            _NETS[key] = {"pol": _layers(d, "p"), "q": _layers(d, "q"), "mu": d["mu"], "sd": d["sd"], "qmu": d["qmu"], "qsd": d["qsd"],
                          "beta": float(d["beta"]), "hold_bias": float(d["hold_bias"]), "n_in": nf, "n_q": int(d["qmu"].shape[0]),
                          "dead_bonus": float(d["dead_bonus"]) if "dead_bonus" in d.files else DEAD_BONUS,
                          "mass": bool(int(d["mass"])) if "mass" in d.files else False} if ok else None
        except (OSError, ValueError, KeyError):
            _NETS[key] = None
    return _NETS[key]


def save(path: Path, pol: list, q: list, mu, sd, qmu, qsd, beta: float, hold_bias: float, extra: Optional[dict] = None) -> None:
    arrs = {"version": np.int32(VERSION), "n_feats": np.int32(int(np.asarray(mu).shape[0])), "bf_version": np.int32(bf.VERSION), "mu": mu.astype(np.float32),
            "sd": sd.astype(np.float32), "qmu": qmu.astype(np.float32), "qsd": qsd.astype(np.float32), "beta": np.float32(beta),
            "hold_bias": np.float32(hold_bias)}
    for pre, layers in (("p", pol), ("q", q)):
        for i, (w, b) in enumerate(layers):
            arrs["%sw%d" % (pre, i)], arrs["%sb%d" % (pre, i)] = np.asarray(w, np.float32), np.asarray(b, np.float32)
    for k, v in (extra or {}).items():
        arrs[k] = np.asarray(v)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrs)
    _NETS.pop(str(path), None)


def scores(net: dict, X: np.ndarray, hold_mask: np.ndarray, beta: Optional[float] = None, hold_bias: Optional[float] = None) -> tuple:
    """(total, policy logit, predicted advantage over hold in thousands of hp) per option row of one board (row 0 = HOLD)."""
    beta = net["beta"] if beta is None else beta
    hold_bias = net["hold_bias"] if hold_bias is None else hold_bias
    logit = forward(net["pol"], (X - net["mu"]) / net["sd"])[:, 0]
    q = forward(net["q"], (q_input(X, net.get("n_q", bf.N_FEATS)) - net["qmu"]) / net["qsd"])
    v = 0.5 * (q[:, 0] + q[:, 1])
    hold_v = v[hold_mask].mean() if hold_mask.any() else 0.0
    adv = v - hold_v
    dead = X[:, DEAD_COL] * net.get("dead_bonus", 0.0)       # cycle a card that has sat in hand 15 s+ (dead-card push)
    return logit + beta * adv + hold_bias * hold_mask + dead, logit, adv


def _hand(state: dict) -> list:
    return [dict(h, slot=h.get("slot", i)) for i, h in enumerate(state.get("hand") or []) if isinstance(h, dict) and h.get("state", "card") == "card"]


def tracked(state: dict, memory: Optional[dict]) -> Optional[dict]:
    """Update the Tracker kept in `memory` (key "policy_tracker", fresh per match) with this state; its snapshot, or None without memory."""
    if memory is None:
        return None
    tr = memory.get("policy_tracker")
    key = (state.get("run"), state.get("match"))
    if not isinstance(tr, Tracker) or memory.get("policy_tracker_key") != key or float(state.get("t") or 0.0) < tr.t - 5.0:
        tr = memory["policy_tracker"] = Tracker()
        memory["policy_tracker_key"] = key
    tr.update(state)
    return tr.snapshot(state)


def rank(state: dict, kb: Optional[dict] = None, path: Path = WEIGHTS, memory: Optional[dict] = None) -> list:
    net = load(path)
    if net is None:
        raise RuntimeError("brain_policy: no usable weights at %s" % path)
    mem = tracked(state, memory)
    frame = frame_of(state)
    opts = bo.options_frame(frame, kb, _hand(state))
    X = option_matrix(frame, opts, kb, mem=mem, extended=net.get("n_in") in (N_FEATS_X, N_FEATS_XC),
                      cards=net.get("n_in") == N_FEATS_XC)
    tot, logit, adv = scores(net, X, np.array([o is None for o in opts]))
    out = [{"play": o, "score": round(float(t), 3), "logit": round(float(l), 3), "adv": round(float(a), 3)}
           for o, t, l, a in zip(opts, tot, logit, adv)]
    out.sort(key=lambda r: -r["score"])
    return out


def pick(state: dict, kb: Optional[dict] = None, path: Path = WEIGHTS, memory: Optional[dict] = None) -> Optional[dict]:
    """The best option: None to hold, else the play dict with its score. Raises when the weights are missing. Pass the same `memory`
    dict on every call of a match (the timing / dead-card features come from it)."""
    r = rank(state, kb, path, memory)
    best = r[0]
    net = load(path)
    if net is not None and net.get("mass"):
        # play / hold on the TOTAL play probability (log-sum-exp over every play option), then the best play: the play mass is spread over
        # ~80 card x spot options, so comparing HOLD with the single best option holds far too often (2026-12-08)
        hold = next((x["score"] for x in r if x["play"] is None), -1e9)
        plays = [x for x in r if x["play"] is not None]
        if not plays:
            return None
        z = np.array([x["score"] for x in plays])
        mass = float(z.max() + np.log(np.exp(z - z.max()).sum()))
        if mass <= hold:
            return None
        best = plays[0]
    if best["play"] is None:
        return None
    return dict(best["play"], score=best["score"], adv=best["adv"])
