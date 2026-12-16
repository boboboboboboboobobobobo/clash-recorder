"""Control panel for the Clash Royale auto-farm: start/stop the recorder, executor and menu autopilot, watch what
they read, and see what has been learned from saved matches.

    python dashboard.py            # opens a WebView2 window (pywebview); falls back to your browser

Local only (127.0.0.1). It starts and stops ONLY the processes it launched itself. The executor mode is your
statement about the opponent (friendly / bots / training); it is not verified.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state"
PORT = 8765
CREATE_NEW_CONSOLE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def tail(path: Path, n: int = 12, width: int = 260) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 60000))
            data = f.read().decode("utf-8", "replace").splitlines()
        return [l[:width] for l in data[-n:]]
    except OSError:
        return []


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Supervisor:
    """Owns the child processes. Nothing outside this object is ever killed."""

    def __init__(self) -> None:
        self.procs: dict[str, subprocess.Popen] = {}
        self.opts = {"mode": "friendly", "autopilot_dry": False, "allow_unverified": False, "executor_dry": False,
                     "upgrade_every": 0}
        self.farm = False
        self.lock = threading.Lock()
        self.paused_for_job: list[str] = []
        self.queued: tuple | None = None        # (job, go) waiting for the running match to end

    def _cmd(self, name: str) -> list[str]:
        py = sys.executable
        if name == "recorder":
            return [py, "-m", "clash_recorder", "run", "--hz", "30"]
        if name == "overlay":
            return [py, "overlay.py"]
        if name == "executor":
            # --max-plays 0: no play limit. With the default 400 the executor ended itself in the middle of a match about every 40 min
            c = [py, "play.py", "--mode", self.opts["mode"], "--max-plays", "0"]
            return c + (["--dry-run"] if self.opts["executor_dry"] else [])
        c = [py, "autopilot.py", "--farm"]
        if self.opts["autopilot_dry"]:
            c.append("--dry-run")
        if self.opts["allow_unverified"]:
            c.append("--allow-unverified")
        if int(self.opts.get("upgrade_every") or 0) > 0:        # farm routine: gold-only upgrades between matches
            c += ["--upgrade-every", str(int(self.opts["upgrade_every"]))]
        return c

    def running(self, name: str) -> bool:
        p = self.procs.get(name)
        return p is not None and p.poll() is None

    def start(self, name: str) -> str:
        with self.lock:
            if name not in ("recorder", "executor", "autopilot", "overlay"):
                return f"unknown process {name}"
            if self.running(name):
                return f"{name} already running"
            if name == "recorder":
                lt = read_json(STATE / "latest.json", {}) or {}
                if time.time() - float(lt.get("wall") or 0) < 3 and not self.running("recorder"):
                    return ("another recorder is already writing state/latest.json (not started by this panel). "
                            "Close it first, otherwise two recorders fight over the file")
            STATE.mkdir(exist_ok=True)
            try:
                from clash_recorder.logrot import rotate_if_big
                rotate_if_big(STATE / f"{name}_stdout.log", 5)
            except Exception:       # noqa: BLE001
                pass
            out = open(STATE / f"{name}_stdout.log", "ab")
            try:
                self.procs[name] = subprocess.Popen(self._cmd(name), cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                                                    creationflags=CREATE_NEW_CONSOLE)
            finally:
                out.close()         # the child has its own handle; ours leaked one per (re)start (1,703 autopilot starts in the log)
            return f"{name} started"

    def stop(self, name: str) -> str:
        with self.lock:
            p = self.procs.get(name)
            if p is None or p.poll() is not None:
                return f"{name} not running"
            p.terminate()
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()
            return f"{name} stopped"

    JOBS = {
        "draft": ("tools/draft_mode.py", []),
        "apply_deck": ("tools/apply_deck.py", []),
        "scan_deck": ("tools/scan_collection.py", []),
        "upgrade": ("tools/auto_upgrade.py", []),
    }

    def job(self, name: str, go: bool) -> str:
        """One-shot tools that click in the game (draft, apply deck, upgrades). The farm's autopilot/executor are paused
        first so they cannot tap Battle in the middle of it; the tools take state/game_lock and refuse during a match."""
        if name not in self.JOBS:
            return "unknown job"
        script, extra = self.JOBS[name]
        if not (ROOT / script).exists():
            return f"{script} is not finished yet"
        busy = self.job_running()
        if busy:
            return f"{busy} already running"
        if self.farm and name != "draft":
            # the watchdog starts it on the home page: pausing here would stop the bot in the middle of a match
            (STATE / "home_ready").unlink(missing_ok=True)
            self.queued = (name, go)
            (STATE / "hold_home").touch()
            return f"{name} is queued: it runs when the current match is over, then the farm goes on by itself"
        return self._run_job(name, go)

    def job_running(self) -> str | None:
        return next((n for n in self.JOBS if self.running(f"job_{n}")), None)

    def _pump_queue(self) -> None:
        """Keep the menu taps on the home page for a queued tool, and start the tool once they are there."""
        if self.queued is None:
            return
        (STATE / "hold_home").touch()
        try:
            ready = time.time() - (STATE / "home_ready").stat().st_mtime < 15
        except OSError:
            ready = False
        if ready and not self._in_match() and self.job_running() is None:
            (name, go), self.queued = self.queued, None
            self._run_job(name, go)
            (STATE / "hold_home").unlink(missing_ok=True)

    def _run_job(self, name: str, go: bool) -> str:
        script, extra = self.JOBS[name]
        paused = [n for n in ("autopilot", "executor") if self.running(n)]
        for n in paused:
            self.stop(n)
        # draft_mode.py is live by default (no --go flag; it only waits for the pick screen you opened); the other tools default to dry run
        cmd = [sys.executable, script] + extra + (["--go"] if go and name != "draft" else [])
        STATE.mkdir(exist_ok=True)
        out = open(STATE / f"job_{name}.log", "wb")
        try:
            self.procs[f"job_{name}"] = subprocess.Popen(cmd, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT,
                                                         creationflags=CREATE_NEW_CONSOLE)
        finally:
            out.close()
        self.paused_for_job = paused
        return f"{name} {'RUNNING (live clicks)' if go else 'dry run'}; paused " + (", ".join(paused) or "nothing") + "." + (" The farm goes on after it." if self.farm else "")

    def farm_on(self) -> str:
        self.farm = True
        msgs = [self.start(n) for n in ("recorder", "executor", "autopilot")]
        return "; ".join(msgs)

    def farm_off(self) -> str:
        self.farm = False
        self.queued = None
        (STATE / "hold_home").unlink(missing_ok=True)
        return "; ".join(self.stop(n) for n in ("autopilot", "executor", "recorder"))

    # Code each process imports. When an improvement agent changes one of these overnight, the process is restarted
    # BETWEEN matches (never mid-match) so the new code is actually used.
    CODE = {
        "executor": ("play.py", "advise.py", "cardlogic.py", "clash_recorder/inputs.py", "clash_recorder/layout.py"),
        "recorder": ("clash_recorder/*.py",),
        "autopilot": ("autopilot.py", "clash_recorder/screens.py", "clash_recorder/inputs.py"),
    }

    def _code_mtime(self, name: str) -> float:
        newest = 0.0
        for pat in self.CODE.get(name, ()):
            for f in ROOT.glob(pat):
                try:
                    newest = max(newest, f.stat().st_mtime)
                except OSError:
                    pass
        return newest

    def _in_match(self) -> bool:
        lt = read_json(STATE / "latest.json", {}) or {}
        return bool(lt.get("in_match")) and time.time() - float(lt.get("wall") or 0) < 5

    def _safe_to_reload(self, name: str, m: float, last_reload: float) -> bool:
        """Reload only at a real break: the recorder is writing fresh state that says no match, the code has been quiet for
        2 min (an agent finished editing, not mid-edit) and this process was not reloaded in the last 10 min (recorder:
        loading its models takes ~5 s, so reloading near a match start blinds the first seconds of the match)."""
        lt = read_json(STATE / "latest.json", {}) or {}
        fresh = time.time() - float(lt.get("wall") or 0) < 3
        if not fresh or lt.get("in_match"):
            return False
        quiet = 120 if name == "recorder" else 30
        gap = 600 if name == "recorder" else 120
        return time.time() - m > quiet and time.time() - last_reload > gap

    def watchdog(self) -> None:
        """Auto-farm keeps its three processes alive (a crashed one is restarted at most every 10 s) and reloads a process
        whose code changed, but only while no match is in progress. Every reload is logged to state/reloads.jsonl."""
        last: dict[str, float] = {}
        loaded: dict[str, float] = {}
        reloaded_at: dict[str, float] = {}
        while True:
            time.sleep(5)
            if not self.farm:
                continue
            self._pump_queue()
            busy = self.job_running()
            for n in ("recorder", "executor", "autopilot"):
                if busy and n != "recorder":
                    continue            # paused for a game tool: restarted on the first pass after it ends
                if not self.running(n) and time.time() - last.get(n, 0) > 10:
                    last[n] = time.time()
                    self.start(n)
                    loaded[n] = self._code_mtime(n)
                    continue
                m = self._code_mtime(n)
                if n not in loaded:
                    loaded[n] = m
                elif m > loaded[n] + 1 and self._safe_to_reload(n, m, reloaded_at.get(n, 0.0)):
                    # changed at least 20 s ago (an agent finished writing) and we are between matches: reload it
                    self.stop(n)
                    self.start(n)
                    loaded[n] = m
                    reloaded_at[n] = time.time()
                    try:
                        with open(STATE / "reloads.jsonl", "a", encoding="utf-8") as f:
                            f.write(json.dumps({"wall": time.time(), "process": n, "code_mtime": m}) + "\n")
                    except OSError:
                        pass


SUP = Supervisor()


def _learning_report() -> dict:
    """What the saved matches say so far. Counts, not conclusions: the sample is small and the opponents are not controlled."""
    piles = {k: 0 for k in ("win", "loss", "draw", "unknown")}
    cards: dict[str, Counter] = {k: Counter() for k in piles}
    dur: dict[str, list] = {k: [] for k in piles}
    reasons: dict[str, Counter] = {k: Counter() for k in piles}
    root = STATE / "matches"
    for pile in piles:
        for sj in (root / pile).glob("*/summary.json"):
            s = read_json(sj, {}) or {}
            piles[pile] += 1
            if s.get("duration_s"):
                dur[pile].append(float(s["duration_s"]))
            for c, n in (s.get("cards_played") or {}).items() if isinstance(s.get("cards_played"), dict) else []:
                cards[pile][c] += n
            for r, n in (s.get("exec_reasons") or {}).items() if isinstance(s.get("exec_reasons"), dict) else []:
                reasons[pile][r] += n
    decided = piles["win"] + piles["loss"]
    return {"piles": piles, "win_rate": round(piles["win"] / decided, 3) if decided else None, "decided": decided,
            "avg_duration": {k: round(sum(v) / len(v)) if v else None for k, v in dur.items()},
            "cards_in_wins": cards["win"].most_common(8), "cards_in_losses": cards["loss"].most_common(8),
            "note": "Small sample, uncontrolled opponents: use as a lead, not proof."}


_LEARN: dict = {"key": None, "t": 0.0, "data": None}
LEARN_MAX_AGE_S = 300.0


def _index_mtime() -> float:
    try:
        return (STATE / "matches" / "index.jsonl").stat().st_mtime
    except OSError:
        return 0.0


def learning_report() -> dict:
    """The report, recomputed only when the match index changed (or after LEARN_MAX_AGE_S). The panel asks every 1.5 s and each
    computation opens every archived summary.json (412 files, 0.45 s measured on 2026-12-05: a third of a core, all day)."""
    key = _index_mtime()
    if _LEARN["data"] is None or key != _LEARN["key"] or time.time() - _LEARN["t"] > LEARN_MAX_AGE_S:
        _LEARN.update(key=key, t=time.time(), data=_learning_report())
    return _LEARN["data"]


_SCORE: dict = {"t": 0.0, "data": None, "key": None, "busy": False}
_SCORE_LOCK = threading.Lock()
SCORE_MIN_GAP_S = 600.0
SCORE_TIMEOUT_S = 600.0
_SCORE_CODE = ("import json, sys; sys.path.insert(0, 'tools'); import scorecard as sc; cards = sc.scorecard(); "
               "print('SCORECARD_JSON' + json.dumps({'matches': cards[-8:], 'trend': sc.trend(cards)}, default=str))")


def _compute_scorecard() -> dict:
    """tools/scorecard.py in a child process at below-normal priority. It parses every log (26 s of CPU with a 369 MB units.jsonl,
    measured 2026-12-05); inside this process it ran in the request thread every 30 s and held the interpreter lock the watchdog
    needs, next to the recorder and executor it competes with for the CPU."""
    flags = CREATE_NEW_CONSOLE | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    try:
        r = subprocess.run([sys.executable, "-c", _SCORE_CODE], cwd=ROOT, capture_output=True, text=True,
                           timeout=SCORE_TIMEOUT_S, creationflags=flags)
        for line in reversed((r.stdout or "").splitlines()):
            if line.startswith("SCORECARD_JSON"):
                return json.loads(line[len("SCORECARD_JSON"):])
        return {"error": ((r.stderr or "").strip().splitlines() or ["scorecard printed nothing"])[-1][:200]}
    except Exception as e:      # noqa: BLE001
        return {"error": repr(e)}


def _score_worker(key: float, compute) -> None:
    try:
        data = compute()
    except Exception as e:      # noqa: BLE001
        data = {"error": repr(e)}
    with _SCORE_LOCK:
        _SCORE.update(data=data, key=key, busy=False)


def scorecard_cached(compute=None, background: bool = True) -> dict | None:
    """The last scorecard; never computed in the caller's thread. A new one is started when the match index has changed since the
    last one, at most every SCORE_MIN_GAP_S, and not while a match is being played."""
    key = _index_mtime()
    with _SCORE_LOCK:
        due = (not _SCORE["busy"] and (_SCORE["data"] is None or key != _SCORE["key"])
               and time.time() - _SCORE["t"] > SCORE_MIN_GAP_S)
        if due and _SCORE["data"] is not None and SUP._in_match():
            due = False
        if due:
            _SCORE.update(busy=True, t=time.time())
    if due:
        args = (key, compute or _compute_scorecard)
        if background:
            threading.Thread(target=_score_worker, args=args, daemon=True).start()
        else:
            _score_worker(*args)
    return _SCORE["data"]


def status() -> dict:
    lt = read_json(STATE / "latest.json", {}) or {}
    age = time.time() - float(lt.get("wall") or 0) if lt.get("wall") else None
    opp = lt.get("opponent") or {}
    return {
        "procs": {n: SUP.running(n) for n in ("recorder", "executor", "autopilot", "overlay")},
        "plan": read_json(STATE / "plan.json"), "now": time.time(), "engine": (read_json(ROOT / "config.json", {}) or {}).get("engine"),
        "jobs": {n: {"running": SUP.running(f"job_{n}"), "tail": tail(STATE / f"job_{n}.log", 4, 200)} for n in SUP.JOBS},
        "farm": SUP.farm, "queued": SUP.queued[0] if SUP.queued else None, "opts": SUP.opts,
        "state": {"status": lt.get("status"), "in_match": lt.get("in_match"), "t": lt.get("t"), "elixir": lt.get("elixir"),
                  "age_s": None if age is None else round(age, 1), "loop_ms": lt.get("loop_ms"),
                  "hand": [h.get("card") or h.get("state") for h in lt.get("hand") or []],
                  "towers": lt.get("towers"), "enemy_units": len(lt.get("enemy_units") or []),
                  "friendly_units": len(lt.get("friendly_units") or []),
                  "opp_elixir": opp.get("elixir_est") if isinstance(opp, dict) else None,
                  "opp_range": [opp.get("elixir_low"), opp.get("elixir_high")] if isinstance(opp, dict) else None,
                  "opp_last": (max(opp.get("recent") or [], key=lambda d: d.get("t") or 0, default=None) if isinstance(opp, dict) else None),
                  "cycle": (opp.get("cycle") if isinstance(opp, dict) else None)},
        "learning": learning_report(),
        "scorecard": scorecard_cached(),
        "exec_tail": [l for l in tail(STATE / "exec_log.jsonl", 8)],
        "autopilot_tail": tail(STATE / "autopilot_log.jsonl", 8),
        "errors_tail": tail(STATE / "errors.log", 6),
        "unknown_screens": sorted(p.name for p in (STATE / "autopilot_unknown").glob("*"))[-6:] if (STATE / "autopilot_unknown").exists() else [],
        "deck": read_json(ROOT / "notes" / "deck_proposal.json"),
    }


def page() -> bytes:
    """The panel's HTML (panel.html next to this file; read on every load so an edit shows after a refresh)."""
    return (ROOT / "panel.html").read_bytes()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def _send(self, body: bytes, ctype: str = "application/json", code: int = 200) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self._send(page(), "text/html; charset=utf-8")
        if path == "/api/status":
            return self._send(json.dumps(status(), default=str).encode())
        if path == "/frame.jpg":
            try:
                return self._send((STATE / "last_frame.jpg").read_bytes(), "image/jpeg")
            except OSError:
                return self._send(b"", "image/jpeg", 404)
        self._send(b"{}", code=404)

    def do_POST(self):
        u = urlparse(self.path)
        a = u.path.removeprefix("/api/")
        q = parse_qs(u.query)
        msg = ""
        if a == "farm_on":
            msg = SUP.farm_on()
        elif a == "farm_off":
            msg = SUP.farm_off()
        elif a.startswith("start_"):
            msg = SUP.start(a[6:])
        elif a.startswith("stop_"):
            msg = SUP.stop(a[5:])
        elif a == "opts":
            m = (q.get("mode") or ["friendly"])[0]
            if m in ("friendly", "bots", "training"):
                SUP.opts["mode"] = m
            SUP.opts["autopilot_dry"] = (q.get("apdry") or ["1"])[0] == "1"
            SUP.opts["allow_unverified"] = (q.get("unver") or ["0"])[0] == "1"
            SUP.opts["executor_dry"] = (q.get("exdry") or ["0"])[0] == "1"
            try:
                SUP.opts["upgrade_every"] = max(0, min(99, int((q.get("upg") or ["0"])[0])))
            except ValueError:
                SUP.opts["upgrade_every"] = 0
            msg = "options saved (apply at next start)"
        elif a.startswith("job_"):
            # the draft helper only waits for a draft screen you opened yourself, so its button starts it live
            msg = SUP.job(a[4:], a[4:] == "draft" or (q.get("go") or ["0"])[0] == "1")
        elif a == "sort":
            r = subprocess.run([sys.executable, "tools/sort_matches.py"], cwd=ROOT, capture_output=True, text=True, timeout=120)
            msg = (r.stdout.strip().splitlines() or ["sorted"])[-1][:200]
        elif a == "deck":
            tool = ROOT / "tools" / "build_deck.py"
            if tool.exists():
                r = subprocess.run([sys.executable, str(tool)], cwd=ROOT, capture_output=True, text=True, timeout=120)
                msg = (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:] or "done"])[-1][:200]
            else:
                msg = "deck builder is not finished yet"
        self._send(json.dumps({"msg": msg}).encode())


def main() -> int:
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=SUP.watchdog, daemon=True).start()
    url = f"http://127.0.0.1:{PORT}/"
    print("panel at", url)
    if "--no-window" in sys.argv:      # server only (testing the page in a browser)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
    try:
        import webview  # pywebview: WebView2 on Windows
        webview.create_window("Clash Farm", url, width=900, height=640, x=0, y=0, min_size=(760, 520), background_color="#0b0e14")
        webview.start()
    except Exception as e:  # no pywebview or no WebView2 runtime: use the browser
        print("webview unavailable (", repr(e), "), opening the browser")
        import webbrowser
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    SUP.farm_off()
    SUP.stop("overlay")
    return 0


if __name__ == "__main__":
    sys.exit(main())
