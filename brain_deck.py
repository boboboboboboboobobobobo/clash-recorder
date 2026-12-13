"""Learned deck chooser: P(deck A beats deck B) from card features, plus a deck search.

Model (numpy only, trained by tools/train_brain_deck.py, weights in data/brain/deck.npz):
  phi(card)  = fixed feature vector from cardlogic.profile (cost, kind, roles, air/ground, splash,
               building, win condition, hp ...) -> generalises to cards never played.
  z(deck)    = masked mean of phi over the cards known for that deck, plus deck aggregates
               (has win condition / air defender / spell, average cost) computed on the known cards.
  logit(A,B) = w . (z(A) - z(B)) + z(A)^T (U V^T - V U^T) z(B)
  The logit is antisymmetric, so P(A beats B) = 1 - P(B beats A) by construction.
Opponent decks are partial (seen cards only); the masked mean handles any number of known cards.

Deck score = mean P(win) against the recent opponent pool (last POOL_N matches' seen decks).
The 95% interval comes from bootstrap refits stored in the npz (refit over resampled matches).

Card levels (2026-12-07 night): the match data carry no levels, so our side's levels come from the account file
(data/account_levels.json, assumed roughly constant over the archived days); z gets one more input, lvl_dev = mean level of
the deck's cards (unknown = account median) - median, and its weight is learned. Opponent levels are unknown (lvl_dev 0).
Weights with the old 19 inputs still load: DeckBrain uses the first len(w) inputs and then applies the old fixed prior,
LEVEL_LOGIT per level of (deck mean level - account median level), instead of the learned input.
"""
from __future__ import annotations

import glob
import itertools
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

import cardlogic as CL

ROOT = Path(__file__).resolve().parent
MATCH_DIR = ROOT / "state" / "matches"
MODEL_PATH = ROOT / "data" / "brain" / "deck.npz"
POOL_N = 300
LEVEL_LOGIT = 0.25          # ASSUMPTION (not learned): ~10% stats per level
MIN_OWN_PLAYS = 3           # a card counts as owned if the account file lists it or we played it this often
DECK_SIZE = 8

CURRENT_DECK = ["Knight", "P.E.K.K.A", "Cannon", "Valkyrie", "Mini P.E.K.K.A", "Skeleton Dragons", "Arrows", "Battle Ram"]

FEATURE_NAMES = ("cost", "troop", "spell", "building", "champion", "hits_air", "flying", "splash",
                 "wincon", "tank", "swarm", "air_splash", "log_hp", "ranged", "buildings_only")
AGG_NAMES = ("has_wincon", "has_air_def", "has_spell", "avg_cost_dev", "lvl_dev")
N_PHI = len(FEATURE_NAMES)
N_Z = N_PHI + len(AGG_NAMES)
N_Z_V1 = N_Z - 1             # weights trained before the level input


# ---------------------------------------------------------------- card features
@lru_cache(maxsize=None)
def _profile(name: str):
    return CL.profile(name)


@lru_cache(maxsize=None)
def phi(name: str) -> tuple:
    p = _profile(name)
    uk = p.unit_kind or ""
    hp = p.hp or 0.0
    v = [
        (p.cost - 4.0) / 2.0,
        float(p.kind == "troop"), float(p.kind == "spell"), float(p.kind == "building"),
        float(p.kind == "champion" or name in CL.CHAMPIONS),
        float(bool(p.hits_air) and p.kind != "spell"), float(bool(p.flying)), float(bool(p.splash)),
        float(p.is_wincon),
        float(uk in ("tank_melee", "tank_killer", "wc_heavy", "mini_tank") or p.role in ("tank", "mini_tank")),
        float(uk in ("swarm", "air_swarm") or p.role == "swarm"),
        float(uk == "air_splash" or p.role == "air_splash"),
        (np.log1p(hp) - 7.0) / 1.5 if hp > 0 else 0.0,
        float(bool(p.range and p.range >= CL.RANGED_MIN_RANGE)),
        float(bool(p.buildings_only)),
    ]
    return tuple(float(x) for x in v)


def is_air_defender(name: str) -> bool:
    p = _profile(name)
    return p.kind != "spell" and bool(p.hits_air) and p.can_defend


def is_spell(name: str) -> bool:
    return _profile(name).kind == "spell"


def is_champion(name: str) -> bool:
    return name in CL.CHAMPIONS or _profile(name).kind == "champion"


def is_wincon(name: str) -> bool:
    return bool(_profile(name).is_wincon)


def cost(name: str) -> float:
    return float(_profile(name).cost)


def lvl_dev(cards, levels: Optional[dict]) -> float:
    """Mean level of the deck minus the account median (unknown levels count as the median); 0 without levels."""
    if not levels:
        return 0.0
    med = float(np.median(list(levels.values())))
    return float(np.mean([levels.get(c, med) for c in cards])) - med


def deck_z(cards: Iterable[str], levels: Optional[dict] = None, n_z: int = N_Z) -> np.ndarray:
    cards = [c for c in cards if c]
    z = np.zeros(N_Z)
    if not cards:
        return z[:n_z]
    z[:N_PHI] = np.mean([phi(c) for c in cards], axis=0)
    z[N_PHI + 0] = float(any(is_wincon(c) for c in cards))
    z[N_PHI + 1] = float(any(is_air_defender(c) for c in cards))
    z[N_PHI + 2] = float(any(is_spell(c) for c in cards))
    z[N_PHI + 3] = (np.mean([cost(c) for c in cards]) - 3.8) / 1.0
    z[N_PHI + 4] = lvl_dev(cards, levels)
    return z[:n_z]


# ---------------------------------------------------------------- data
def load_matches(match_dir: Path = MATCH_DIR) -> list:
    """[{name, wall, result(1/0), ours:[cards], opp:[cards]}] for archived win/loss matches with known cards."""
    out = []
    for pile in ("win", "loss"):
        for d in sorted(glob.glob(str(Path(match_dir) / pile / "*" / ""))):
            try:
                s = json.load(open(os.path.join(d, "summary.json"), encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if s.get("result") not in ("win", "loss"):
                continue
            ours = sorted(k for k in (s.get("cards_played") or {}) if k)
            opp = set()
            try:
                with open(os.path.join(d, "events.jsonl"), encoding="utf-8") as f:
                    for line in f:
                        if '"enemy_deploy"' not in line:
                            continue
                        e = json.loads(line)
                        if e.get("type") == "enemy_deploy" and e.get("card"):
                            opp.add(e["card"])
            except (OSError, ValueError):
                pass
            if not ours or not opp:
                continue
            out.append({"name": s.get("name") or os.path.basename(os.path.normpath(d)),
                        "wall": float(s.get("wall_start") or 0.0),
                        "result": 1.0 if s["result"] == "win" else 0.0,
                        "ours": ours, "opp": sorted(opp)})
    out.sort(key=lambda m: m["wall"])
    return out


def pairs(matches: list, levels: Optional[dict] = None, n_z: int = N_Z) -> tuple:
    """Two samples per match: (ours vs opp, result) and (opp vs ours, 1 - result). levels: our account levels (opponent: unknown)."""
    A, B, y = [], [], []
    for m in matches:
        za, zb = deck_z(m["ours"], levels, n_z), deck_z(m["opp"], None, n_z)
        A += [za, zb]; B += [zb, za]; y += [m["result"], 1.0 - m["result"]]
    return np.array(A).reshape(-1, n_z), np.array(B).reshape(-1, n_z), np.array(y)


# ---------------------------------------------------------------- model
def _sig(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -30, 30)))


def logit(params: dict, zA: np.ndarray, zB: np.ndarray) -> np.ndarray:
    w, U, V = params["w"], params["U"], params["V"]
    M = U @ V.T - V @ U.T
    return (zA - zB) @ w + np.einsum("ni,ij,nj->n", np.atleast_2d(zA), M, np.atleast_2d(zB))


def fit(zA, zB, y, rank=2, l2=1.0, l2_m=5.0, steps=1500, lr=0.05, seed=0) -> dict:
    """Adam on mean log-loss + l2*|w|^2/n + l2_m*(|U|^2+|V|^2)/n (heavy ridge: the data are small)."""
    rng = np.random.default_rng(seed)
    n = max(len(y), 1)
    nz = zA.shape[1]
    P = {"w": np.zeros(nz), "U": rng.normal(0, 0.05, (nz, rank)), "V": rng.normal(0, 0.05, (nz, rank))}
    m = {k: np.zeros_like(v) for k, v in P.items()}
    s = {k: np.zeros_like(v) for k, v in P.items()}
    for t in range(1, steps + 1):
        M = P["U"] @ P["V"].T - P["V"] @ P["U"].T
        p = _sig((zA - zB) @ P["w"] + np.einsum("ni,ij,nj->n", zA, M, zB))
        g = (p - y) / n
        G = {"w": (zA - zB).T @ g + 2 * l2 * P["w"] / n}
        GM = (zA * g[:, None]).T @ zB                       # d/dM
        GA = GM - GM.T                                      # M antisymmetric in U,V
        G["U"] = GA @ P["V"] + 2 * l2_m * P["U"] / n
        G["V"] = -GA @ P["U"] + 2 * l2_m * P["V"] / n
        for k in P:
            m[k] = 0.9 * m[k] + 0.1 * G[k]
            s[k] = 0.999 * s[k] + 0.001 * G[k] ** 2
            P[k] -= lr * (m[k] / (1 - 0.9 ** t)) / (np.sqrt(s[k] / (1 - 0.999 ** t)) + 1e-8)
    return P


def predict(params: dict, zA, zB) -> np.ndarray:
    return _sig(logit(params, np.atleast_2d(zA), np.atleast_2d(zB)))


# ---------------------------------------------------------------- saved model
def save_model(path: Path, main: dict, boots: list, pool: list, cost_range: tuple, meta: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, w=main["w"], U=main["U"], V=main["V"],
             bw=np.array([b["w"] for b in boots]), bU=np.array([b["U"] for b in boots]),
             bV=np.array([b["V"] for b in boots]),
             pool_z=np.array([deck_z(d, None, len(main["w"])) for d in pool]).reshape(-1, len(main["w"])),
             cost_range=np.array(cost_range, dtype=float),
             meta=np.array(json.dumps(meta)))


class DeckBrain:
    def __init__(self, path: Path = MODEL_PATH):
        d = np.load(path, allow_pickle=False)
        self.main = {"w": d["w"], "U": d["U"], "V": d["V"]}
        self.boots = [{"w": d["bw"][i], "U": d["bU"][i], "V": d["bV"][i]} for i in range(len(d["bw"]))]
        self.pool_z = d["pool_z"]
        self.cost_range = tuple(float(x) for x in d["cost_range"])
        self.meta = json.loads(str(d["meta"]))
        self.n_z = int(len(self.main["w"]))
        self.learned_levels = self.n_z > N_Z_V1

    def _z(self, deck, levels=None) -> np.ndarray:
        return deck_z(deck, levels if self.learned_levels else None, self.n_z)

    def _adj(self, deck, levels) -> float:
        return 0.0 if self.learned_levels else level_logit(deck, levels)

    def win_prob(self, deck_a, deck_b, levels_a: Optional[dict] = None) -> float:
        return float(predict(self.main, self._z(deck_a, levels_a), self._z(deck_b))[0])

    def _pool_scores(self, params, Z: np.ndarray) -> np.ndarray:
        """Mean P(win) of each row of Z (decks) against the opponent pool, vectorised."""
        w, M = params["w"], params["U"] @ params["V"].T - params["V"] @ params["U"].T
        L = (Z @ w)[:, None] - (self.pool_z @ w)[None, :] + (Z @ M) @ self.pool_z.T
        return _sig(L).mean(axis=1)

    def score(self, deck, levels: Optional[dict] = None) -> dict:
        Z = self._z(deck, levels)[None, :]
        adj = self._adj(deck, levels)
        p = float(self._pool_scores(self.main, Z)[0])
        bs = np.array([self._pool_scores(b, Z)[0] for b in self.boots]) if self.boots else np.array([p])
        f = lambda q: float(_sig(np.log(q / (1 - q)) + adj))
        return {"deck": list(deck), "win": f(p), "raw_win": p, "lo": f(float(np.percentile(bs, 2.5))),
                "hi": f(float(np.percentile(bs, 97.5))), "level_logit": adj}

    def search(self, owned: Iterable[str], levels: Optional[dict] = None, top: int = 5,
               cost_range: Optional[tuple] = None, max_exhaustive: int = 400_000) -> list:
        owned = sorted(set(owned))
        lo_c, hi_c = cost_range or self.cost_range
        combos = legal_decks(owned, lo_c, hi_c, max_exhaustive)
        if not combos:
            return []
        Z = np.array([self._z(c, levels) for c in combos])
        adj = np.array([self._adj(c, levels) for c in combos])
        s = self._pool_scores(self.main, Z)
        s = _sig(np.log(s / (1 - s)) + adj)
        order = np.argsort(-s)[: max(top * 4, top)]
        out = [self.score(combos[i], levels) for i in order]
        out.sort(key=lambda r: -r["win"])
        return out[:top]


# ---------------------------------------------------------------- legality / owned / levels
def legal(deck, lo_c: float = 0.0, hi_c: float = 99.0) -> bool:
    deck = list(deck)
    if len(deck) != DECK_SIZE or len(set(deck)) != DECK_SIZE:
        return False
    if not any(is_wincon(c) for c in deck) or not any(is_air_defender(c) for c in deck):
        return False
    if not any(is_spell(c) for c in deck) or sum(is_champion(c) for c in deck) > 1:
        return False
    avg = sum(cost(c) for c in deck) / DECK_SIZE
    return lo_c - 1e-9 <= avg <= hi_c + 1e-9


def legal_decks(owned: list, lo_c: float, hi_c: float, max_exhaustive: int = 400_000) -> list:
    from math import comb
    if comb(len(owned), DECK_SIZE) <= max_exhaustive:
        return [list(c) for c in itertools.combinations(owned, DECK_SIZE) if legal(c, lo_c, hi_c)]
    # large collections: random legal samples (the caller only needs good candidates)
    rng = np.random.default_rng(0)
    seen, out = set(), []
    for _ in range(max_exhaustive):
        c = tuple(sorted(rng.choice(owned, DECK_SIZE, replace=False)))
        if c not in seen and legal(c, lo_c, hi_c):
            seen.add(c); out.append(list(c))
    return out


def owned_cards(matches: Optional[list] = None, min_plays: int = MIN_OWN_PLAYS) -> list:
    """Account file's unlocked cards plus any card we played in at least min_plays archived matches."""
    names = set()
    try:
        from clash_recorder import collection as COL
        names |= set(COL.load_account().owned())
    except Exception:
        pass
    if matches is None:
        matches = load_matches()
    cnt = {}
    for m in matches:
        for c in m["ours"]:
            cnt[c] = cnt.get(c, 0) + 1
    names |= {c for c, k in cnt.items() if k >= min_plays}
    return sorted(n for n in names if CL.known(n))


def account_levels() -> dict:
    try:
        from clash_recorder import collection as COL
        return COL.load_account().levels()
    except Exception:
        return {}


def level_logit(deck, levels: Optional[dict]) -> float:
    if not levels:
        return 0.0
    med = float(np.median(list(levels.values())))
    lv = [levels.get(c, med) for c in deck]
    return LEVEL_LOGIT * (float(np.mean(lv)) - med)
