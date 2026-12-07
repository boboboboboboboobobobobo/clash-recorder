"""Labelled crops of OUR OWN units (2026-12-07).

The enemy crop saver only ever pictures cards we faced, so cards we play (and draft cards) had no labelled pictures. Our own plays
name themselves: the hand tracker emits a `card_played` event with the card, and the new friendly unit(s) that appear on our half
within PLAY_WINDOW_S of it are that card. Each saved crop gets a sidecar json with the label, so every match we play is labelled data.

Rules (kept simple and conservative, a wrong label is worse than none):
  - a play opens a window [t - LEAD_S, t + PLAY_WINDOW_S]; only friendly tracks first seen inside it are candidates;
  - the first new track fixes the drop point; later new tracks count only within DROP_RADIUS of it (a swarm), other tracks are ignored;
  - two plays whose windows overlap are both dropped (the tracks could belong to either card);
  - one crop per track, sampled once the track is SETTLE_S old (the deploy animation is over), capped per match and per run.
Friendly crops have blue team colour: keep them in their own folder; tools/train_unit_svm.py reads them only with --friendly.
"""
from __future__ import annotations

from typing import Any, Optional

PLAY_WINDOW_S = 1.5
LEAD_S = 0.3            # the card_played time is when the slot emptied; a fast deploy can show its badge a frame earlier
DROP_RADIUS = 70.0      # reference px around the first new unit of a play
SETTLE_S = 0.6          # sample the crop this long after the track first appeared
SPELLS = frozenset({"Arrows", "Fireball", "Zap", "The Log", "Rocket", "Poison", "Freeze", "Lightning", "Tornado", "Earthquake",
                    "Rage", "Giant Snowball", "Barbarian Barrel", "Royal Delivery", "Clone", "Mirror", "Graveyard", "Void"})
CROPS_PER_MATCH, CROPS_PER_RUN = 120, 2000


class FriendlyCropLabeler:
    """Pairs card_played events with new friendly tracks. Feed `on_play` for each card_played event and `update` every logged frame;
    `update` returns [(unit dict, label)] whose crop should be saved now."""

    def __init__(self, per_match: int = CROPS_PER_MATCH, per_run: int = CROPS_PER_RUN):
        self.per_match, self.per_run = per_match, per_run
        self.saved_run = 0
        self.reset()

    def reset(self) -> None:
        self.plays: list[dict[str, Any]] = []        # {"t", "card", "drop": (x, y) | None, "tracks": set, "ambiguous": bool}
        self.seen: set = set()                        # every friendly track id seen this match
        self.pending: dict[Any, dict] = {}            # track id -> {"label", "first_t", "play_t"}
        self.done: set = set()
        self.saved_match = 0

    def on_play(self, t: float, card: Optional[str]) -> None:
        if not card or card in SPELLS:
            return
        play = {"t": float(t), "card": card, "drop": None, "tracks": set(), "ambiguous": False}
        for p in self.plays:
            if abs(p["t"] - play["t"]) < PLAY_WINDOW_S + LEAD_S:
                p["ambiguous"] = play["ambiguous"] = True
                for tid in p["tracks"]:
                    self.pending.pop(tid, None)
        self.plays.append(play)

    def update(self, t: float, units: list[dict]) -> list[tuple[dict, str]]:
        self.plays = [p for p in self.plays if t - p["t"] <= PLAY_WINDOW_S + SETTLE_S + 2.0]
        for u in units:
            tid = u.get("track_id")
            if u.get("team") != "friendly" or tid is None or u.get("stale"):
                continue
            if tid in self.seen:
                continue
            self.seen.add(tid)
            first_t = t - float(u.get("age_s") or 0.0)
            if u.get("side") not in (None, "your_half") or u.get("tower_box"):
                continue
            cands = [p for p in self.plays if p["t"] - LEAD_S <= first_t <= p["t"] + PLAY_WINDOW_S]
            if len(cands) != 1 or cands[0]["ambiguous"]:
                continue
            p = cands[0]
            if p["drop"] is None:
                p["drop"] = (u["x"], u["y"])
            elif (u["x"] - p["drop"][0]) ** 2 + (u["y"] - p["drop"][1]) ** 2 > DROP_RADIUS ** 2:
                continue
            p["tracks"].add(tid)
            self.pending[tid] = {"label": p["card"], "first_t": first_t, "play_t": p["t"]}
        out = []
        for u in units:
            tid = u.get("track_id")
            info = self.pending.get(tid)
            if info is None or u.get("team") != "friendly" or u.get("stale") or tid in self.done:
                continue
            if t - info["first_t"] < SETTLE_S:
                continue
            if self.saved_match >= self.per_match or self.saved_run >= self.per_run:
                break
            self.done.add(tid)
            self.pending.pop(tid, None)
            self.saved_match += 1
            self.saved_run += 1
            out.append((u, info["label"]))
        return out


def sidecar(label: str, unit: dict, match: int, t: float, run: str) -> dict:
    """The json written next to a friendly crop."""
    return {"label": label, "source": "card_played", "team": "friendly", "run": run, "match": match, "t": round(t, 2),
            "x": round(float(unit["x"]), 1), "y": round(float(unit["y"]), 1), "track_id": unit.get("track_id"),
            "recognised_as": unit.get("type")}
