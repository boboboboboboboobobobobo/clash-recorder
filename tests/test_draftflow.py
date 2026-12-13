"""Tests for clash_recorder.draftflow with a fake backend. The draft frames are SYNTHETIC (no real draft screen has been
captured yet): three textured cards, each with a magenta elixir drop at its top-left corner, on a blue background."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from clash_recorder import draftflow as df
from clash_recorder.inputs import VK_F9

ROOT = Path(__file__).resolve().parents[1]
CFG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
RECT = (100, 50, 100 + 524, 50 + 868)
NAMES = ["Hog Rider", "Fireball", "Knight", "Valkyrie", "Furnace", "Zap", "Giant", "Cannon", "Archers", "Skeletons"]
DROP = cv2.cvtColor(np.uint8([[[150, 220, 230]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
XS = (40, 200, 360)          # card left edges: spacing 160, card width 136


def art(name):
    rng = np.random.RandomState(sum(ord(c) * (i + 1) for i, c in enumerate(name)))
    a = np.repeat(rng.randint(30, 200, (40, 30, 1)).astype(np.uint8), 3, axis=2)      # grey art: no magenta noise
    return cv2.resize(a, (136, 177), interpolation=cv2.INTER_CUBIC)


def card_img(name):
    c = art(name)
    cv2.circle(c, (16, 16), 12, DROP, -1)
    return c


def draft_frame(offer):
    f = np.zeros((868, 524, 3), np.uint8)
    f[:] = (120, 60, 20)
    for x, n in zip(XS, offer):
        f[300:300 + 177, x:x + 136] = card_img(n)
    return f


def battle_frame():
    f = np.zeros((868, 524, 3), np.uint8)
    f[:] = (60, 120, 60)
    x0, y0, x1, y1 = CFG["battle_hud_icon"]["roi"]
    f[y0:y1, x0:x1] = DROP
    return f


def home_frame():
    f = np.zeros((868, 524, 3), np.uint8)
    f[:] = (160, 80, 30)
    return f


class Env:
    def __init__(self, frames):
        self.frames, self.i, self.clicks, self.f9, self.front, self.cov = frames, 0, [], False, True, False

    auto_from = 10 ** 9      # from this frame index on, every grab moves to the next frame (time passing)

    def grab(self):
        f = self.frames[min(self.i, len(self.frames) - 1)].copy()
        if self.i >= self.auto_from:
            self.i += 1
        return f, RECT

    def click(self, pt):
        self.clicks.append(pt)
        self.i += 1          # the game shows the next offer

    def key_down(self, vk):
        return self.f9 and vk == VK_F9

    def in_front(self):
        return self.front

    def covered(self):
        return self.cov

    def rect(self):
        return RECT


@pytest.fixture
def cards_dir(tmp_path):
    d = tmp_path / "cards"
    d.mkdir()
    for n in NAMES:
        img = draft_frame([n, n, n])[300:477, XS[0]:XS[0] + 136]
        cv2.imwrite(str(d / f"{n}.png"), img)
    return d


def runner(env, cards_dir, tmp_path, logs, **kw):
    kw.setdefault("picker", lambda off, picked=(): {"pick": off[0], "ranking": [{"card": off[0], "total": 1, "breakdown": {}, "notes": []}],
                                                    "summary": {}})
    kw.setdefault("require_real", False)       # synthetic frames have no 'Choose Your Card' title (the live runner requires it)
    return df.DraftRunner(env, CFG, df.CardMatcher(cards_dir), logs.append, frames_dir=tmp_path / "frames",
                          cards_dir=tmp_path / "out", **kw)


def run(r, n=200):
    t = 0.0
    out = None
    for _ in range(n):
        out = r.tick(t)
        t += 0.3
        if r.stopped or r.done:
            break
    return out


def test_find_offers_and_matcher(cards_dir):
    f = draft_frame(["Hog Rider", "Fireball", "Knight"])
    boxes = df.find_offers(f, CFG)
    assert boxes is not None and len(boxes) == 3
    assert [b[0] for b in boxes] == [x - 4 for x in XS]   # drop sits 4 px inside the card; box starts 8 px before it
    m = df.CardMatcher(cards_dir)
    got = [m.identify(df.crop(f, b))[0] for b in boxes]
    assert got == ["Hog Rider", "Fireball", "Knight"]


def test_no_offers_on_other_screens():
    assert df.find_offers(home_frame(), CFG) is None
    assert df.find_offers(battle_frame(), CFG) is None
    two = draft_frame(["Knight", "Zap", "Giant"])
    two[300:477, XS[2]:XS[2] + 136] = 0
    assert df.find_offers(two, CFG) is None


def test_matcher_unknown_card_returns_none(cards_dir):
    m = df.CardMatcher(cards_dir)
    odd = card_img("Totally New Card Name")
    assert m.identify(odd)[0] is None
    assert df.CardMatcher(cards_dir / "missing").identify(odd) == (None, 0.0)


def test_full_draft_eight_picks_then_battle(cards_dir, tmp_path):
    offers = [[NAMES[(i + k) % 10] for k in range(3)] for i in range(8)]
    frames = []
    for o in offers:
        frames.append(draft_frame(o))
    frames += [home_frame(), battle_frame()]
    env = Env(frames)
    env.auto_from = 8
    logs = []
    r = runner(env, cards_dir, tmp_path, logs)
    out = run(r)
    assert r.done, (out, logs[-3:])
    assert len(env.clicks) == 8 and len(r.picked) == 8
    assert r.picked == [o[0] for o in offers]
    # tap = centre of the first card (reference px -> screen px through the window rectangle)
    x = RECT[0] + (XS[0] - 4 + (XS[0] - 4 + int(160 * 0.85))) / 2.0
    assert abs(env.clicks[0][0] - x) <= 1
    picks = [x for x in logs if x["event"] == "pick"]
    assert len(picks) == 8 and picks[0]["offered"] == offers[0] and picks[0]["chosen"] == offers[0][0]
    assert "ranking" in picks[0] and Path(picks[0]["frame"]).exists()
    done = [x for x in logs if x["event"] == "draft_complete"][0]
    assert done["deck"] == r.picked and not done["partial"]


def test_dry_run_never_clicks(cards_dir, tmp_path):
    env = Env([draft_frame(["Knight", "Zap", "Giant"])])
    logs = []
    r = runner(env, cards_dir, tmp_path, logs, dry_run=True)
    run(r)
    assert env.clicks == [] and r.stopped
    assert [x for x in logs if x["event"] == "pick"][0]["dry_run"] is True


def test_refuses_when_already_in_battle(cards_dir, tmp_path):
    env = Env([battle_frame()])
    r = runner(env, cards_dir, tmp_path, [])
    run(r)
    assert r.stopped and "battle" in r.reason and env.clicks == []


def test_waits_on_home_until_timeout(cards_dir, tmp_path):
    env = Env([home_frame()])
    r = runner(env, cards_dir, tmp_path, [], timeout_s=5)
    run(r)
    assert r.stopped and "within" in r.reason and env.clicks == []


def test_f9_kills(cards_dir, tmp_path):
    env = Env([draft_frame(["Knight", "Zap", "Giant"])])
    env.f9 = True
    r = runner(env, cards_dir, tmp_path, [])
    run(r)
    assert r.stopped and "F9" in r.reason and env.clicks == []


def test_not_in_front_means_no_click(cards_dir, tmp_path):
    env = Env([draft_frame(["Knight", "Zap", "Giant"])])
    env.front = False
    r = runner(env, cards_dir, tmp_path, [], timeout_s=10)
    run(r)
    assert env.clicks == []


def test_max_actions_cap(cards_dir, tmp_path):
    frames = [draft_frame([NAMES[(i + k) % 10] for k in range(3)]) for i in range(8)]
    env = Env(frames)
    r = runner(env, cards_dir, tmp_path, [], max_actions=3)
    run(r)
    assert len(env.clicks) == 3 and "max actions" in r.reason


def test_unidentified_cards_take_middle(cards_dir, tmp_path):
    env = Env([draft_frame(["N1 new", "N2 new", "N3 new"]), battle_frame()])
    logs = []
    r = runner(env, cards_dir, tmp_path, logs)
    run(r, 20)
    p = [x for x in logs if x["event"] == "pick"][0]
    assert p["offered"] == [None, None, None] and p["chosen_index"] == 1 and len(env.clicks) == 1
    assert list((tmp_path / "out" / "_unknown").glob("*.png"))


def test_real_choose_pick_is_used(cards_dir, tmp_path):
    env = Env([draft_frame(["Hog Rider", "Knight", "Zap"])])
    logs = []
    r = df.DraftRunner(env, CFG, df.CardMatcher(cards_dir), logs.append, frames_dir=tmp_path / "f", cards_dir=tmp_path / "o", require_real=False)
    run(r, 5)
    p = [x for x in logs if x["event"] == "pick"][0]
    # 2026-12-07: the default picker is draftscore.choose_pick (deck checklist + look-ahead; on pick 1 it may value the scarcer small spell)
    from clash_recorder import draftscore
    want = draftscore.choose_pick(["Hog Rider", "Knight", "Zap"])["pick"]
    assert p["chosen"] == want and p["ranking"][0]["card"] == want and "lookahead" in p["ranking"][0]["breakdown"]


def test_lock(tmp_path):
    p = tmp_path / "lock"
    df.acquire_lock("a", p, now=1000.0)
    with pytest.raises(df.LockBusy):
        df.acquire_lock("b", p, now=1010.0)
    import os
    os.utime(p, (1000.0, 1000.0))
    assert df.acquire_lock("c", p, stale_s=600, now=1000.0 + 601) == p       # stale: taken over
    assert json.loads(p.read_text())["owner"] == "c"
    df.release_lock(p)
    assert not p.exists()
    df.release_lock(p)       # no error twice


def test_latest_in_match(tmp_path):
    p = tmp_path / "latest.json"
    p.write_text(json.dumps({"in_match": True, "wall": 100.0}))
    assert df.latest_in_match(p, now=105.0)
    assert not df.latest_in_match(p, now=200.0)          # stale file
    p.write_text(json.dumps({"in_match": False, "wall": 100.0}))
    assert not df.latest_in_match(p, now=101.0)
    assert not df.latest_in_match(tmp_path / "none.json")


def test_unknown_cards_file(tmp_path, monkeypatch):
    p = tmp_path / "u.json"
    fixed = df.ADVISOR_CARDS        # the old fixed list, still available on request
    miss = df.note_unknown_cards(["Knight", "Hog Rider", "Furnace", "Fireball"], p, fixed)
    assert miss == ["Furnace", "Hog Rider"]
    doc = json.loads(p.read_text())
    assert doc["Hog Rider"]["count"] == 1
    df.note_unknown_cards(["Hog Rider"], p, fixed)
    assert json.loads(p.read_text())["Hog Rider"]["count"] == 2
    assert df.note_unknown_cards(["Knight"], tmp_path / "x.json", fixed) == []
    # default (2026-12-07): the scorer's coverage; Wizard / Hog Rider have rules. Mother Witch has one too by now, so its
    # coverage is faked to check that a card without rules is reported
    from clash_recorder import draftscore as ds
    real = ds.coverage
    monkeypatch.setattr(ds, "coverage", lambda name: "data" if name == "Mother Witch" else real(name))
    ds._C.pop("c:Mother Witch", None)
    try:
        assert df.note_unknown_cards(["Wizard", "Hog Rider", "Mother Witch"], tmp_path / "y.json") == ["Mother Witch"]
    finally:
        ds._C.pop("c:Mother Witch", None)


def test_save_exemplar_names(tmp_path):
    img = tmp_path / "c.png"
    cv2.imwrite(str(img), card_img("Zap"))
    out = df.save_exemplar(img, "hog rider", tmp_path / "cards")
    assert out.name == "Hog Rider.png"
    assert df.save_exemplar(img, "Hog Rider", tmp_path / "cards").name == "Hog Rider__2.png"
    with pytest.raises(ValueError):
        df.save_exemplar(img, "Not A Card", tmp_path / "cards")


def test_cli_outcome_and_image(tmp_path, cards_dir, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import draft_mode
    log = tmp_path / "log.jsonl"
    assert draft_mode.log_outcome("win", log) == 1
    df.append_jsonl(log, {"event": "draft_complete", "deck": ["Knight"]})
    assert draft_mode.log_outcome("win", log) == 0
    assert json.loads(log.read_text().splitlines()[-1])["result"] == "win"
    f = tmp_path / "f.png"
    cv2.imwrite(str(f), home_frame())
    assert draft_mode.read_image(f, CFG) == 1


def test_deck_screen_rows_of_four_are_not_a_draft():
    # real frame of the Decks tab (4 cards per row with elixir drops; saved by the dry run on 2026-11-26)
    p = ROOT / "data" / "screens" / "menu_decks.png"
    assert df.find_offers(cv2.imread(str(p)), CFG) is None
    f = draft_frame(["Knight", "Zap", "Giant"])
    f[300:477, 480:516] = card_img("Cannon")[:, :36]       # a fourth drop in the same row
    cv2.circle(f, (500, 316), 12, DROP, -1)
    assert df.find_offers(f, CFG) is None


def test_real_pick_frame_names_all_three_cards_via_cardart(tmp_path, monkeypatch):
    monkeypatch.setattr(df, "load_draft_extra", lambda *a, **k: 0)     # keep draft.load()'s cached document untouched
    frame = cv2.imread(str(ROOT / "data" / "screens_draft" / "frames" / "20261126-190107_005_unknown.png"))
    if frame is None:
        pytest.skip("saved real frame missing")
    logs = []
    env = Env([frame, frame, frame])
    seen = {}

    def picker(off, picked=()):
        seen["offered"] = list(off)
        return {"pick": off[0], "ranking": [{"card": off[0], "total": 1, "breakdown": {}, "notes": []}], "summary": {}}

    r = df.DraftRunner(env, CFG, df.CardMatcher(tmp_path / "none"), logs.append, frames_dir=tmp_path / "f",
                       cards_dir=tmp_path / "c", picker=picker, dry_run=True, confirm_ticks=1, save_frames=False)
    run(r, 20)
    assert seen.get("offered") == ["Rocket", "Fireball", "Freeze"]
    pick_rec = [x for x in logs if x.get("event") == "pick"][0]
    assert pick_rec["offered"] == ["Rocket", "Fireball", "Freeze"] and pick_rec["chosen"] == "Rocket"
