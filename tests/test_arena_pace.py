"""Troop speed measured on the recordings (crsim/arena.py REAL_PACE, CHARGE_RUN)."""
from crsim.arena import REAL_PACE, Arena


def walked(card, pace, charge, seconds=4.0, y=2.0):
    a = Arena(levels=[{}, {card: 8}])
    a.pace, a.charge_run = pace, charge
    a.elixir = [10, 10]
    a.deploy_card(1, card, 3.5, y, pay=False)
    a.run(1.0)
    e = a.units(1)[0]
    y0 = e.y
    a.run(seconds)
    return e.y - y0


def test_pace_scales_walking():
    for card in ("Knight", "Giant", "Hog Rider"):
        assert abs(walked(card, REAL_PACE, False, 2.0) / walked(card, 1.0, False, 2.0) - REAL_PACE) < 0.06


def test_battle_ram_doubles_its_speed_and_nothing_else_does():
    assert walked("Battle Ram", 1.0, True) > 1.3 * walked("Battle Ram", 1.0, False)
    assert walked("Knight", 1.0, True) == walked("Knight", 1.0, False)


def test_pace_survives_clone():
    a = Arena()
    a.pace, a.charge_run = 1.175, True
    b = a.clone()
    assert (b.pace, b.charge_run) == (1.175, True)
