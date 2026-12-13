"""Opponent response during the look-ahead (crsim's look-ahead used to let the enemy idle for the whole horizon).

Two policies, both deterministic:
- AnswerModel (learned from the archives, 'fit' matches only): after our deploy of card X, the opponent answers with the card of its
  known deck that most often followed X within ANSWER_WINDOW s in the logs (smoothed by how often that card answers anything), at its
  typical spot (median tile per answer card, mirrored to our play's lane) after the median delay, if its elixir estimate covers the cost.
  No answer is predicted when "no deploy within the window" was the most common outcome after X.
- oracle_deploys(name, t): what the opponent ACTUALLY deployed in the next horizon (enemy tracks first seen with age < 1.5 s in the units
  log), as a baseline for what a perfect answer model could buy.
apply(arena, deploys) queues [(delay, card, x, y)] (tiles) for team 1 without paying (the elixir check is the policy's job).
"""
from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

from crsim import cards as C
from crsim import fromstate as FS

ANSWER_WINDOW = 6.0
FRESH_AGE = 1.5
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PATH = Path(__file__).resolve().parent / "answers.json"


def _fresh_deploys(tr: dict, team: str) -> list:
    """[(t_deploy, card or None, x, y)] of fresh deploys of one team from sim.archive.tracks() output (card None = untyped; swarm
    duplicates and death spawns within 1 s / 2.5 tiles of a deploy merged)."""
    out = []
    for (tm, tid), obs in sorted(tr.items(), key=lambda kv: kv[1][0][0]):
        if tm != team:
            continue
        t, u = obs[0]
        if float(u.get("age_s") or 0.0) > FRESH_AGE:
            continue
        card = u.get("type") or None
        if card is not None:
            cs = C.card_spec(card, 4)
            if cs is None or cs.kind == "spell":
                continue
        x, y = FS.ground_tile(u)
        td = t - float(u.get("age_s") or 0.0)
        if any(abs(td - t2) < 1.0 and abs(x - x2) + abs(y - y2) < 2.5 for t2, _, x2, y2 in out):
            continue
        out.append((td, card, x, y))
    out.sort(key=lambda d: d[0])
    return out


class AnswerModel:
    def __init__(self, counts=None, pos=None, delay=None, n_any=None):
        self.counts = counts or {}        # our card -> {their card | "": n}
        self.pos = pos or {}              # their card -> [x, y] (tiles, mirrored to the right lane)
        self.delay = delay or {}          # their card -> median delay s
        self.n_any = n_any or {}          # their card -> times it answered anything

    @classmethod
    def fit(cls, only: str = "fit", limit: int = 0) -> "AnswerModel":
        from . import archive as A
        counts: dict = defaultdict(Counter)
        pos = defaultdict(list)
        delay = defaultdict(list)
        for name, sp, rows, tr, events in A.tracks(limit=limit, only=only):
            ours = [d for d in _fresh_deploys(tr, "friendly") if d[1]]
            theirs = _fresh_deploys(tr, "enemy")
            for t, card, x, y in ours:
                ans = [d for d in theirs if t < d[0] <= t + ANSWER_WINDOW]
                if not ans:
                    counts[card][""] += 1
                    continue
                typed = [d for d in ans if d[1]]
                if not typed:
                    counts[card]["?"] += 1            # answered, card unknown: counts against 'no answer' only
                    continue
                td, c2, x2, y2 = typed[0]
                counts[card][c2] += 1
                mirror = x < 8.5
                pos[c2].append((17.0 - x2 if mirror else x2, y2))
                delay[c2].append(td - t)
        n_any = Counter()
        for cnt in counts.values():
            for c, n in cnt.items():
                if c and c != "?":
                    n_any[c] += n
        P = {c: [statistics.median(v[0] for v in vs), statistics.median(v[1] for v in vs)] for c, vs in pos.items()}
        D = {c: statistics.median(v) for c, v in delay.items()}
        return cls({k: dict(v) for k, v in counts.items()}, P, D, dict(n_any))

    def save(self, path: Path = DEFAULT_PATH) -> None:
        Path(path).write_text(json.dumps({"counts": self.counts, "pos": self.pos, "delay": self.delay, "n_any": self.n_any}, indent=0,
                                         sort_keys=True), encoding="utf-8")

    @classmethod
    def load(cls, path: Path = DEFAULT_PATH) -> "AnswerModel":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(d["counts"], d["pos"], d["delay"], d["n_any"])

    def answer(self, play: Optional[dict], deck: list, opp_elixir: float, play_tile: Optional[tuple] = None) -> list:
        """[(delay, card, x, y)] (tiles) for our play (None = hold -> no answer)."""
        if not play or not play.get("card"):
            return []
        cnt = self.counts.get(play["card"]) or {}
        tot = sum(cnt.values())
        if tot and cnt.get("", 0) * 2 > tot:
            return []
        cnt = {c: n for c, n in cnt.items() if c and c != "?"}
        tot = sum(cnt.values())
        cands = [c for c in deck if c in self.pos and not C.is_spell(c)] if deck else []
        if not cands:
            cands = [c for c in self.pos if self.n_any.get(c, 0) >= 20]
        if not cands:
            return []
        tot_any = sum(self.n_any.values()) or 1
        best = max(cands, key=lambda c: ((cnt.get(c, 0) + 2.0 * self.n_any.get(c, 0) / tot_any) / (tot + 2.0), c))
        cost = C.cost(best) or 3.0
        dl = float(self.delay.get(best, 2.0))
        if opp_elixir + dl / 2.8 + 1e-6 < cost:
            return []
        x, y = self.pos[best]
        if play_tile is not None and play_tile[0] < 8.5:
            x = 17.0 - x
        return [(dl, best, x, y)]


def apply(arena, deploys: list) -> None:
    for dl, card, x, y in deploys:
        if isinstance(card, str):
            arena.deploy_card(1, card, x, y, delay=max(0.0, dl), pay=False)
        else:                                           # an untyped oracle deploy: (delay, coarse dict, x, y)
            spec = C.generic_unit(card)
            arena.pending.append((arena.t + max(0.0, dl), "unit", (1, spec, x, y, 1, None)))


_UNITS_CACHE: dict = {}


def _match_dir(name: str) -> Optional[Path]:
    for d in (ROOT / "state" / "matches").glob(f"*/{name}"):
        return d
    return None


def oracle_deploys(name: str, t: float, horizon: float = 12.0) -> list:
    """[(delay, card or coarse dict, x, y)] of every enemy deploy really seen in (t, t + horizon] of match `name`."""
    if name not in _UNITS_CACHE:
        import sys
        if str(ROOT / "tools") not in sys.path:
            sys.path.append(str(ROOT / "tools"))
        import validate_arena as VA
        d = _match_dir(name)
        _UNITS_CACHE.clear() if len(_UNITS_CACHE) > 40 else None
        _UNITS_CACHE[name] = [u for u in VA.read_jsonl(d / "units.jsonl") if "t" in u and "units" in u] if d else []
    out = []
    seen = set()
    for ur in _UNITS_CACHE[name]:
        if ur["t"] <= t - 3.0:
            continue
        if ur["t"] > t + horizon:
            break
        for u in ur["units"]:
            if u.get("team") != "enemy" or not FS._valid(u):
                continue
            k = u.get("track_id")
            if k in seen:
                continue
            seen.add(k)
            age = float(u.get("age_s") or 0.0)
            td = ur["t"] - age
            if td <= t or age > FRESH_AGE:
                continue
            x, y = FS.ground_tile(u)
            card = u.get("type") if u.get("type") and C.card_spec(u["type"], 4) is not None else (u.get("coarse") or {})
            if isinstance(card, str) and any(c == card and abs(d0 - (td - t)) < 1.0 for d0, c, _, _ in out):
                continue
            out.append((td - t, card, x, y))
    return out


__all__ = ["AnswerModel", "apply", "oracle_deploys"]
