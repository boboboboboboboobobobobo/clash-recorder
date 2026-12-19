"""Live per-unit typing for the recorder: tracks, the probabilistic troop model, velocity (notes/unit_recognition.md).

`TrackTyper` sits between the badge detector and the smoother in recorder.py:

    tt.update(t, reading.units, img, cfg, live_clocks)     # adds d["track_id"], stores crops, schedules classification
    ... smoother.update ...
    fields = tt.public(d, t)                               # what goes into latest.json for one unit

* One `UnitTrackBuilder` per team (enemy, friendly). Every unit gets a track id, an age and a velocity (reference px/s, least squares
  over the last `VEL_WINDOW_S` seconds; absent until 3 samples spanning 0.25 s exist).
* Typing: `UnitTyper.classify_track` (about 40 ms) runs when a track has 1, 3, 9, 27 ... samples (3x more observations than the
  last call, at most `MAX_CALLS` per track), each time with the newest crops. In threaded mode the call runs on ONE worker thread and
  the result is picked up by a later frame (the loop never waits); without a thread (tests) it runs inline. The model is loaded in the
  constructor (about 2 s), before the first frame.
* `type` is the card if p >= 0.5, else the sprite family if its p >= 0.5, else None. A unit whose model answer has not arrived yet has
  type None. The old colour typer is only a fallback when the model is missing, and its "Tombstone" is dropped (measured: mostly Valkyrie).
* Enemy tracks (2026-12-03): the NAME comes from the real-crop classifier alone (`apply_svm`, unit_svm.decide_scores), on every call of
  the older model and again every `SVM_REFRESH_S` on a fresh crop; no confident, consistent answer = `type` None. The older model still
  supplies `coarse` / `group`, and its own name is kept as `model_type` in the guess. Without data/unit_svm the older behaviour applies.
* Friendly units are typed only when the deck is known (`allowed`): the model has no friendly crops, so the pool is the deck's cards
  and `type_src` says "model_deck" (calibration NOT verified).
* `elixir context` (deploy_cost / max_cost) is deliberately NOT passed: no saved data has an observed cost, and the opponent model's own
  elixir estimate is built from these types (circular).
"""
from __future__ import annotations

import queue
import threading
from typing import Any, Callable, Iterable, Optional

from .unit_types import UnitTrackBuilder, UnitTyper
from .units import clock_disk_in_crop, clock_on_unit, unit_crop

MAX_CALLS = 9
# Recorder cycle 2: calls scheduled by track AGE, plus one when the unit first crosses the river, and a crop kept every CROP_EVERY_S.
# The old schedule (samples 1, 3, 9, 27, 81, 243, crops only at those calls) was tuned at ~4-10 Hz; at ~20 fps every crop and three of the
# six calls fell in the first 1.35 s (deploy clock, spawn pose) and the next call came 4 s / 12 s later. Measured on the 226 labelled real
# crops linked to their recorded rows (match left out of the gold set): the model on the crop itself is right 42 % (age < 0.6 s), 48 %
# (0.6-1.5 s), 46 % (1.5-4 s), 48 % (>= 4 s), but the RECORDED type was right only 30 % (1.5-4 s) and 23 % (>= 4 s): old tracks kept an
# early guess. Improver cycle 5: a name held for many calls must not fall back to None (224313_m2 track 24, Giant 14 times, then unnamed):
# a later answer replaces a named guess only when it names a different card with p >= STICKY_REPLACE_P (`_merge_guess`).
CALL_AGES = (0.0, 0.4, 1.2, 2.5, 4.5, 7.5, 11.0, 16.0)
CROP_EVERY_S = 0.35
RIVER_Y_TT = 395.0
STICKY_REPLACE_P = 0.7
HOLD_VOTES = 4            # refused classifier votes a named enemy track keeps its name for (see _merge_guess)
# 2026-12-17 (12 live matches of run 20261217-161455): 11 % of the fresh enemy sightings were tracks the classifier called decoration, and
# crsim.fromstate turned each into a generic enemy unit (19 % of the frames had one; one sat beside our king tower from 174 s on for up to
# 124 s). The time a track had been called decoration without a break was bimodal: under 1 s 876 sightings (deploy clocks, a real troop
# follows), 1-2 s 116, 2-4 s 105, 4 s and longer 896. `decor_s` is that time; the recorder drops an enemy unit at DECOR_DROP_S.
DECOR_DROP_S = 1.5
VEL_WINDOW_S = 0.6
VEL_MIN_SPAN_S = 0.25
CAND_PUBLISHED = 3
COARSE_FIELDS = (("air", "air_ground"), ("speed", "speed"), ("range", "range"), ("hp", "hp_class"), ("archetype", "archetype"))
# Recorder cycle 3: Spear Goblins vs Goblins by behaviour (no gold crop of Spear Goblins exists and the 67x61 crops do not separate them).
# Spear Goblins (range 5 tiles) stop short of their target and stay; Goblins walk into contact. A track on our half that moved >= STOP_MOVED
# tiles and then held within STOP_TOL tiles for >= STOP_HOLD_S with the nearest target (our tower sprite box or a fresh friendly badge) at
# least RANGED_MIN_D tiles away (and at most RANGED_MAX_D: further is a stall, not an attack) gets `ranged` True. Measured on the archive
# (units.jsonl, first stop on our half, badge to the nearest target): Archers (range 5) median 5.2 tiles, Mini P.E.K.K.A 2.0, Skeleton
# Army 1.95, 'Goblins'-typed tracks bimodal (55 % < 3.5, 45 % >= 3.5). A track that stopped in contact first is never flagged.
STOP_MOVED, STOP_TOL, STOP_HOLD_S = 2.0, 0.35, 1.0
RANGED_MIN_D, RANGED_MAX_D, CONTACT_D = 3.5, 7.5, 2.0
OUR_TOWER_BOXES = ((135, 508, 199, 592), (385, 508, 444, 592), (249, 565, 323, 657))   # tiles.TOWER_SPRITES own_*
TILE_W_TT, TILE_H_TT = 22.08, 18.05
RANGED_RELABEL = {"Goblins": "Spear Goblins"}
# Replay over the archive (state/matches/*/*/units.jsonl, 4 Hz rows, recorded type = majority per track): `ranged` fires on 23 % of
# Archers tracks (81 % of the Archers tracks that stopped on our half), but also on 19 of 51 stopped melee tracks (Mini P.E.K.K.A, Giant,
# Skeleton Army, Skeletons: stopped by a defender whose badge was not detected), and on 50 of 106 stopped 'Goblins' tracks. Mixture
# estimate: about a third to a half of the flagged 'Goblins' are Spear Goblins, so the name is NOT replaced: it is published as
# `type_behaviour` ("Spear Goblins") beside `ranged`, and the relabel waits for labelled Spear Goblins crops to check it (set True to apply).
RELABEL_BY_BEHAVIOUR = False


def _box_tiles(x: float, y: float, b: tuple) -> float:
    dx = max(b[0] - x, 0.0, x - b[2]) / TILE_W_TT
    dy = max(b[1] - y, 0.0, y - b[3]) / TILE_H_TT
    return (dx * dx + dy * dy) ** 0.5


def target_distance(x: float, y: float, friendly: list) -> float:
    """Tiles from a badge to the nearest of our tower sprites / friendly badges."""
    d = min(_box_tiles(x, y, b) for b in OUR_TOWER_BOXES)
    for fx, fy in friendly:
        d = min(d, (((fx - x) / TILE_W_TT) ** 2 + ((fy - y) / TILE_H_TT) ** 2) ** 0.5)
    return d


def stop_update(st: dict, t: float, x: float, y: float, friendly: list) -> None:
    """Per enemy track and fresh detection: keep the stop anchor and set st['ranged'] / st['contact'] (see the constants above)."""
    if st.get("org") is None:
        st["org"] = (x, y)
    ox, oy = st["org"]
    st["moved"] = max(st.get("moved", 0.0), (((x - ox) / TILE_W_TT) ** 2 + ((y - oy) / TILE_H_TT) ** 2) ** 0.5)
    a = st.get("anchor")
    if a is None or (((x - a[1]) / TILE_W_TT) ** 2 + ((y - a[2]) / TILE_H_TT) ** 2) ** 0.5 > STOP_TOL:
        st["anchor"] = (t, x, y)
        st["stop_d"] = None
        return
    if st["moved"] < STOP_MOVED or y < RIVER_Y_TT:
        return
    d = target_distance(x, y, friendly)
    st["stop_d"] = d if st.get("stop_d") is None else min(st["stop_d"], d)
    if t - a[0] < STOP_HOLD_S:
        return
    if st["stop_d"] <= CONTACT_D:
        st["contact"] = True
    elif RANGED_MIN_D <= st["stop_d"] <= RANGED_MAX_D and not st.get("contact"):
        st["ranged"] = True


OLD_TYPER_DROP = {"Tombstone"}           # the colour typer's Tombstone was mostly Valkyrie (4 of 39 sampled were real)


def compact(g: dict[str, Any]) -> dict[str, Any]:
    """The small, JSON-safe part of a classify_track result that latest.json carries."""
    coarse = g.get("coarse") or {}
    summary: dict[str, Any] = {}
    probs: dict[str, float] = {}
    for src, dst in COARSE_FIELDS:
        dist = coarse.get(src)
        if dist:
            val = max(dist, key=dist.get)
            summary[dst] = val
            probs[dst] = round(float(dist[val]), 3)
    if summary:
        summary["p"] = probs
    return {"type": g.get("type"), "type_p": round(float(g.get("type_p") or 0.0), 3),
            "candidates": [[n, round(float(p), 3)] for n, p in (g.get("candidates") or [])[:CAND_PUBLISHED]],
            "coarse": summary, "group": g.get("group"), "p_not_unit": g.get("p_not_unit")}


def velocity(points: list, now: Optional[float] = None) -> Optional[tuple[float, float]]:
    """(vx, vy) reference px/s from the track's last `VEL_WINDOW_S` seconds, or None with too little data."""
    if len(points) < 3:
        return None
    end = points[-1][0]
    pts = [p for p in points[-40:] if p[0] >= end - VEL_WINDOW_S]
    if len(pts) < 3 or pts[-1][0] - pts[0][0] < VEL_MIN_SPAN_S:
        return None
    n = len(pts)
    mt = sum(p[0] for p in pts) / n
    den = sum((p[0] - mt) ** 2 for p in pts)
    if den <= 1e-9:
        return None
    mx, my = sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n
    vx = sum((p[0] - mt) * (p[1] - mx) for p in pts) / den
    vy = sum((p[0] - mt) * (p[2] - my) for p in pts) / den
    return round(float(vx), 1), round(float(vy), 1)


SVM_CROPS = 5              # newest wide crops of the track that vote (only those inside unit_svm.SPAN_S of the newest)
NONE_CAND_P = 0.45         # highest candidate probability published for a track the classifier refused to name
SVM_REFRESH_S = 0.3        # the real-crop classifier votes again on every fresh crop (CROP_EVERY_S), between the older model's calls
# 2026-12-03, replay of 4,435 labelled crops through this path (tools/eval_unit_svm.py, models that never saw the crop's run):
# * the name came from the older model's call schedule (CALL_AGES, last call at 16 s) and track ids often move to another unit (two labelled
#   crops of one track 4-8 s apart show different cards in 38 % of pairs): tracks older than 16 s carried a wrong name 24 % of the time.
#   Hence SVM_REFRESH_S: the classifier costs ~1 ms per crop and its scores are cached per crop.
# * when the classifier gave no answer the older model's name stayed: that name was right 47 times, wrong 70 times and on a non-unit 50
#   times. Hence no answer = unnamed (the older model's name is kept as `model_type`, its coarse fields and group stay).


def _crop_scores(svm, wide: list) -> list:
    """Per-crop class probabilities of the newest crops (oldest first). `wide` holds crops or {"t", "im", "p"} entries (p = cached scores);
    entries older than unit_svm.SPAN_S against the newest are left out."""
    from .unit_svm import SPAN_S
    ents = wide[-SVM_CROPS:]
    t_new = ents[-1].get("t") if isinstance(ents[-1], dict) else None
    out = []
    for e in ents:
        if not isinstance(e, dict):
            out.append(svm.scores(e))
            continue
        if t_new is not None and e.get("t") is not None and t_new - e["t"] > SPAN_S:
            continue
        if e.get("p") is None:
            e["p"] = svm.scores(e["im"])
        out.append(e["p"])
    return out


def apply_svm(guess: Optional[dict], svm, wide: list, seen: Optional[Iterable[str]] = None) -> Optional[dict]:
    """The classifier trained on by-eye labelled real crops (unit_svm) decides an enemy track's name: a confident, consistent answer names
    it, anything else (decoration, an unknown card, crops that disagree) leaves it unnamed. Without a classifier or a crop the older
    model's guess is returned unchanged. `seen`: the opponent's cards already seen this match (unit_svm.seen_boost)."""
    if svm is None or not wide:
        return guess
    from .unit_svm import decide_scores, seen_boost, with_prior
    scores = _crop_scores(svm, wide)
    boost = seen_boost(seen, svm.classes) if seen else None
    if boost is not None:
        scores = [with_prior(sc, svm.classes, boost) for sc in scores]
    kind, label, p, top = decide_scores(scores, svm.classes, getattr(svm, "decision", None))
    g = dict(guess or {"type": None, "type_p": 0.0, "candidates": [], "coarse": {}, "group": None, "p_not_unit": None})
    if g.get("type_src") != "svm":
        g["model_type"] = g.get("type")                 # what the older model said, for the logs
    g["svm"] = [label, round(p, 3)]
    g["type_src"] = "svm"
    cands = [[n, round(q, 3)] for n, q in top if n not in ("other", "not_a_unit")]
    if kind == "name":
        g.update(type=label, type_p=round(p, 3), p_not_unit=None, candidates=cands)
    elif kind == "not_unit":
        g.update(type=None, type_p=0.0, p_not_unit=round(p, 3), candidates=[])
    else:
        # crsim/fromstate.resolve_type takes candidates[0] as the name at p >= 0.5 (or >= 0.3 when the card is in the opponent's seen deck):
        # the best guess of a refused answer was right 49 % of the time at p >= 0.5 and 30 % below, so it is published below that bar
        g.update(type=None, type_p=0.0, p_not_unit=None, candidates=[[n, min(q, NONE_CAND_P)] for n, q in cands])
    return g


def _merge_guess(old: Optional[dict], new: dict) -> dict:
    """The guess to keep after a new answer: a named old guess survives an unnamed answer, a family-level answer for the same sprite, or a
    different card below STICKY_REPLACE_P (candidates / coarse still come from the new answer)."""
    if not old or not old.get("type") or new.get("type") == old.get("type"):
        return new
    if new.get("type_src") == "svm":
        # the classifier re-votes on every fresh crop (a track can jump to another unit), but a refused vote whose best candidate is still
        # the old name is the same troop seen badly for a moment: keep the name instead of blinking to "?" (2026-12-04, run 20261204-154032:
        # 22 of 54 enemy tracks changed name, most of them name -> ? -> same name)
        cands = new.get("candidates") or []
        if new.get("type") is None and cands and cands[0][0] == old["type"]:
            kept = dict(new)
            kept["type"], kept["type_p"], kept["type_held"] = old["type"], old.get("type_p"), True
            return kept
        # 2026-12-05 (run 20261205-123725, 20 live matches): 45 % of enemy unit sightings had no name and unnamed attackers were in the lane in
        # 30 of 31 windows where a tower lost 600+ hp. Of the gaps inside a named track 793 came back with the SAME name and 257 with another;
        # holding the name for the first second of a gap was right for 73 % of the held sightings. A refused vote (not a decoration) therefore
        # keeps the name for HOLD_VOTES more votes (about 1.2 s at one vote per 0.3 s), then lets go.
        if new.get("type") is None and new.get("p_not_unit") is None and int(old.get("held_n") or 0) < HOLD_VOTES:
            kept = dict(new)
            kept["type"], kept["type_p"], kept["type_held"] = old["type"], old.get("type_p"), True
            kept["held_n"] = int(old.get("held_n") or 0) + 1
            return kept
        return new
    nt, np_ = new.get("type"), float(new.get("type_p") or 0.0)
    if nt is not None and np_ >= STICKY_REPLACE_P:
        return new
    kept = dict(new)
    kept["type"], kept["type_p"] = old["type"], old.get("type_p")
    kept["type_held"] = True
    return kept


class TrackTyper:
    def __init__(self, typer: UnitTyper, threaded: bool = False, allowed: Optional[Callable[[], Optional[Iterable[str]]]] = None,
                 warm: bool = True, boost: Optional[Callable[[], Optional[dict]]] = None,
                 seen: Optional[Callable[[], Optional[Iterable[str]]]] = None) -> None:
        self.typer = typer
        self.allowed_fn = allowed
        self.boost_fn = boost            # perception round 2026-11-27: enemy prior boosts (draft pool, cards seen this match)
        self.seen_fn = seen              # 2026-12-18: the opponent's cards seen this match, a prior for the real-crop classifier
        self.builders = {"enemy": UnitTrackBuilder("enemy"), "friendly": UnitTrackBuilder("friendly")}
        self.state: dict[tuple, dict[str, Any]] = {}      # (team, tid) -> {"calls", "next_n", "pending", "guess"}
        self.has_model = (typer.model is not None) if warm else None    # loads the model now (about 2 s) unless warm=False
        self.calls = 0
        self.call_ms: list[float] = []
        self.threaded = threaded
        self._lock = threading.Lock()
        self._q: "queue.Queue" = queue.Queue(maxsize=16)
        self._worker: Optional[threading.Thread] = None
        self.last_error: Optional[BaseException] = None
        self._epoch = 0
        self.svm = None
        self.svm_calls = 0               # votes of the real-crop classifier between the older model's calls
        try:
            from pathlib import Path
            from .unit_svm import UnitSVM
            self.svm = UnitSVM(Path(__file__).resolve().parent.parent)
        except Exception:               # no trained model on disk: the older model alone, as before
            self.svm = None

    # ---- lifecycle -------------------------------------------------------------------------------------------
    def load_in_background(self) -> None:
        """Load the model on a daemon thread (perception round 2026-11-27: ~5 s at start-up); `has_model` is None until it is in, and
        no unit is typed meanwhile (the colour typer is only the fallback for a missing model, not for a loading one)."""
        def _load() -> None:
            try:
                ok = self.typer.model is not None
            except Exception:
                ok = False
            self.has_model = ok
        threading.Thread(target=_load, name="clash-typing-load", daemon=True).start()

    def reset(self) -> None:
        """New match: forget every track (results of calls still running for old tracks are dropped by key)."""
        self.builders = {"enemy": UnitTrackBuilder("enemy"), "friendly": UnitTrackBuilder("friendly")}
        with self._lock:
            self.state = {}
        self._epoch = self._epoch + 1

    def close(self) -> None:
        if self._worker is not None:
            self._q.put(None)

    # ---- per frame -------------------------------------------------------------------------------------------
    def update(self, t: float, units: list[dict[str, Any]], img, cfg: dict[str, Any], clocks: Optional[list] = None) -> None:
        for team, b in self.builders.items():
            b.update(t, units)
        friendly = [(d["x"], d["y"]) for d in units if d.get("team") == "friendly" and not d.get("stale")]
        for d in units:
            tid = d.get("track_id")
            team = d.get("team")
            b = self.builders.get(team)
            if tid is None or b is None or d.get("stale"):
                continue
            tr = b.track(tid)
            if tr is None:
                continue
            key = (team, tid)
            with self._lock:
                st = self.state.setdefault(key, {"calls": 0, "next_n": 1, "pending": False, "guess": None, "k": 0, "river": False,
                                                 "crop_t": None, "wide": [], "svm_t": None, "svm_busy": False})
                if team == "enemy":
                    stop_update(st, t, d["x"], d["y"], friendly)
                age = t - tr["first_t"]
                river = (team == "enemy" and not st["river"] and d.get("y", 0.0) >= RIVER_Y_TT)
                due = (st["calls"] < MAX_CALLS and not st["pending"]
                       and ((st["k"] < len(CALL_AGES) and age >= CALL_AGES[st["k"]]) or river))
                want_crop = due or st["crop_t"] is None or t - st["crop_t"] >= CROP_EVERY_S
            if self.has_model and not due and want_crop and (team == "enemy" or self.allowed_fn):
                crop = unit_crop(img, d, cfg)
                if crop.size:
                    ck = clock_on_unit(d, clocks) if clocks else None
                    b.add_crop(tid, crop.copy(), clock_disk_in_crop(img.shape, d, ck, cfg) if ck else None)
                    st["crop_t"] = t
                    self._add_wide(st, team, img, d, cfg, t)
                    self._svm_refresh(key, st, t)
            if not due or not self.has_model:
                if self.has_model is False and team == "enemy":
                    self._old_typer(d, img, cfg, clocks)
                continue
            allowed = None
            if team == "friendly":
                allowed = list(self.allowed_fn() or []) if self.allowed_fn else []
                if not allowed:
                    continue                 # no deck knowledge: leave friendly units untyped
            ck = clock_on_unit(d, clocks) if clocks else None
            disk = clock_disk_in_crop(img.shape, d, ck, cfg) if ck else None
            crop = unit_crop(img, d, cfg)
            if crop.size == 0:
                continue
            b.add_crop(tid, crop.copy(), disk)
            self._add_wide(st, team, img, d, cfg, t)
            n = len(tr["points"])
            boost = None
            if team == "enemy" and self.boost_fn is not None:
                try:
                    boost = self.boost_fn() or None
                except Exception:
                    boost = None
            job = {"key": key, "epoch": self._epoch, "n": n, "allowed": allowed, "boost": boost, "wide": list(st.get("wide") or []),
                   "seen": self._seen() if team == "enemy" else None,
                   "track": {"points": list(tr["points"]), "crops": list(tr["crops"]), "disks": list(tr["disks"]),
                             "cluster_n": tr.get("cluster_n")}}
            with self._lock:
                st["pending"] = True
                st["next_n"] = max(n, 1) * 3
                st["crop_t"] = t
                st["svm_t"] = t
                if river:
                    st["river"] = True
                while st["k"] < len(CALL_AGES) and age >= CALL_AGES[st["k"]]:
                    st["k"] += 1
            self._submit(job)

    def _add_wide(self, st: dict, team: str, img, d: dict, cfg: dict, t: Optional[float] = None) -> None:
        """Keep the newest wide crops of an enemy track for the real-crop classifier ({"t", "im", "p": scores once computed})."""
        if self.svm is None or team != "enemy":
            return
        w = unit_crop(img, d, cfg, wide=True)
        if w.size:
            st["wide"] = (st.get("wide") or [])[-(SVM_CROPS - 1):] + [{"t": t, "im": w.copy(), "p": None}]

    def _svm_refresh(self, key: tuple, st: dict, t: float) -> None:
        """Between the older model's calls: let the real-crop classifier vote again on the newest crops (about 1 ms, on the worker)."""
        if self.svm is None or key[0] != "enemy" or not st.get("wide") or st.get("svm_busy") or st.get("guess") is None:
            return
        if st.get("svm_t") is not None and t - st["svm_t"] < SVM_REFRESH_S:
            return
        if self.threaded and self._q.qsize() >= self._q.maxsize // 2:
            return                               # the worker is behind: the older model's calls keep the room, this track votes at its next crop
        st["svm_t"] = t
        st["svm_busy"] = True
        self._submit({"key": key, "epoch": self._epoch, "svm_only": True, "wide": list(st["wide"]), "seen": self._seen()})

    def _seen(self) -> Optional[list]:
        if self.seen_fn is None:
            return None
        try:
            return list(self.seen_fn() or []) or None
        except Exception:
            return None

    def _old_typer(self, d: dict, img, cfg: dict, clocks) -> None:
        if not self.typer.examples:
            return
        ck = clock_on_unit(d, clocks) if clocks else None
        disk = clock_disk_in_crop(img.shape, d, ck, cfg) if ck else None
        name = self.typer.classify(unit_crop(img, d, cfg), exclude_disk=disk)[0]
        d["_old_type"] = None if name in OLD_TYPER_DROP else name

    # ---- classification (inline or on the worker) ------------------------------------------------------------
    def _submit(self, job: dict) -> None:
        if not self.threaded:
            self._run(job)
            return
        if self._worker is None:
            self._worker = threading.Thread(target=self._loop, name="clash-typing", daemon=True)
            self._worker.start()
        try:
            self._q.put_nowait(job)
        except queue.Full:
            with self._lock:                      # drop the call; the track asks again at its next sample
                st = self.state.get(job["key"])
                if st and job.get("svm_only"):
                    st["svm_busy"] = False
                elif st:
                    st["pending"] = False
                    st["next_n"] = job["n"] + 1

    def _loop(self) -> None:
        while True:
            job = self._q.get()
            if job is None:
                return
            self._run(job)

    def _run(self, job: dict) -> None:
        import time
        t0 = time.perf_counter()
        if job.get("svm_only"):
            self._run_svm_only(job)
            return
        guess = None
        try:
            kw = {"allowed": job["allowed"]} if job["allowed"] else {}
            if job.get("boost"):
                kw["prior_boost"] = job["boost"]
            guess = compact(self.typer.classify_track(job["track"], **kw))
            if job["key"][0] == "friendly":
                guess["type_src"] = "model_deck"
        except Exception as exc:                  # a bad crop must not kill the thread
            self.last_error = exc
        try:
            if job["key"][0] == "enemy":
                guess = apply_svm(guess, self.svm, job.get("wide") or [], job.get("seen"))
        except Exception as exc:                  # a bad crop must not kill the thread
            self.last_error = exc
        ms = (time.perf_counter() - t0) * 1000.0
        with self._lock:
            self.calls += 1
            self.call_ms.append(ms)
            if job["epoch"] != self._epoch:
                return
            st = self.state.get(job["key"])
            if st is not None:
                st["pending"] = False
                st["calls"] += 1
                if guess is not None:
                    st["guess"] = _merge_guess(st["guess"], guess)

    def _run_svm_only(self, job: dict) -> None:
        with self._lock:
            st = self.state.get(job["key"]) if job["epoch"] == self._epoch else None
            base = dict(st["guess"]) if st is not None and st.get("guess") else None
        guess = None
        try:
            if base is not None:
                guess = apply_svm(base, self.svm, job["wide"], job.get("seen"))
        except Exception as exc:                  # a bad crop must not kill the thread
            self.last_error = exc
        with self._lock:
            self.svm_calls += 1
            st = self.state.get(job["key"]) if job["epoch"] == self._epoch else None
            if st is not None:
                st["svm_busy"] = False
                if guess is not None and st.get("guess") is not None:
                    st["guess"] = guess

    # ---- output ----------------------------------------------------------------------------------------------
    def public(self, d: dict[str, Any], t: float) -> dict[str, Any]:
        """Fields for one unit (detection or smoother echo): track_id, age_s, vx/vy, type, type_p, candidates, coarse, group."""
        out: dict[str, Any] = {}
        tid, team = d.get("track_id"), d.get("team")
        b = self.builders.get(team)
        tr = b.track(tid) if (b is not None and tid is not None) else None
        if tr is not None:
            out["track_id"] = tid
            out["age_s"] = round(max(0.0, t - tr["first_t"]), 2)
            v = velocity(tr["points"])
            if v is not None:
                out["vx"], out["vy"] = v
        with self._lock:
            st = self.state.get((team, tid))
            g = st["guess"] if st else None
            ranged = bool(st and st.get("ranged"))
        if ranged:
            out["ranged"] = True
        if g is not None:
            out["type"] = g["type"]
            out["type_p"] = g["type_p"]
            out["candidates"] = g["candidates"]
            out["coarse"] = g["coarse"]
            out["group"] = g["group"]
            if g.get("p_not_unit"):
                out["p_not_unit"] = g["p_not_unit"]
                if g.get("type_src") == "svm" and team == "enemy":
                    out["decor_s"] = round(max(0.0, t - st.setdefault("decor_t0", t)), 2)
            elif st is not None:
                st.pop("decor_t0", None)
            out["type_src"] = g.get("type_src", "model")
            if ranged and g["type"] in RANGED_RELABEL:
                out["type_behaviour"] = RANGED_RELABEL[g["type"]]
                if RELABEL_BY_BEHAVIOUR:
                    out["type_model"] = g["type"]
                    out["type"] = RANGED_RELABEL[g["type"]]
                    out["type_src"] = out["type_src"] + "+behaviour"
        else:
            out["type"] = d.get("_old_type")
            if out["type"] is not None:
                out["type_src"] = "colour"
        return out
