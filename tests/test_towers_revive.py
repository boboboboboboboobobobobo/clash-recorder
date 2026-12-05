"""A princess tower declared destroyed after its bar was hidden comes back when confident reads continue (timeline of 20261126-224910 m1:
right tower 1890, bar missing ~70.3-71.8 s, then 1890 / frac 1.0 / digit conf 0.51-0.57 every frame and the tracker kept 0 'destroyed')."""
from clash_recorder.towers import BarRead, TowerTracker


def _full(v=1890, frac=1.0, conf=0.55):
    return BarRead(True, frac, str(v), v, conf)


def _run(after):
    tr = TowerTracker(1.5)
    t = 0.0
    for _ in range(20):                                   # healthy full tower: learns the maximum
        tr.update({"your_right": _full(conf=0.9)}, t)
        t += 0.1
    # bar hidden (covered). Perception round 2026-11-27: a FULL tower is called destroyed only after towers.HIDDEN_MAX_S without its plate
    # (1.7 s used to be enough; that was the phantom), so the test hides it that long before checking the revive.
    from clash_recorder.towers import HIDDEN_MAX_S
    for _ in range(int(HIDDEN_MAX_S * 10) + 2):
        tr.update({"your_right": BarRead(False)}, t)
        t += 0.1
    assert tr.publish()["towers_src"]["your_right"] == "destroyed"
    for r in after:
        tr.update({"your_right": r}, t)
        t += 0.1
    return tr.publish()


def test_hidden_bar_then_confident_reads_revives_the_tower():
    pub = _run([_full() for _ in range(6)])
    assert pub["towers_abs"]["your_right"] == 1890 and pub["towers_src"]["your_right"] in ("revived", "digits+bar")
    assert _run([_full() for _ in range(4)])["towers_src"]["your_right"] == "revived"


def test_rubble_and_stray_reads_stay_destroyed():
    pub = _run([_full(), BarRead(False), _full(), BarRead(False), _full(conf=0.2), _full(v=900, frac=0.1)])
    assert pub["towers_src"]["your_right"] == "destroyed"
