"""Card coverage (2026-12-08): every card the advisor can meet (card_facts.json pool plus the event cards of cards_all.json, e.g. in Triple Draft)
has a hand-set or role-derived play style and an attack role; the cards a draft analysis found without a play rule (Battle Healer, Fisherman,
Goblin Demolisher, Mother Witch, Night Witch, Sparky, Zappies) and the event cards defend when attacked and are never sent alone to the bridge."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import advise  # noqa: E402
import cardlogic as cl  # noqa: E402
from clash_recorder import tiles as T  # noqa: E402
from test_advise_rules import KB, SCALE, state, typed  # noqa: E402

FACTS = json.loads((ROOT / "data" / "card_facts.json").read_text(encoding="utf-8"))["cards"]
POOL = sorted(set(FACTS) | set(cl.all_card_names()))
DRAFT_GAP = ["Battle Healer", "Fisherman", "Goblin Demolisher", "Mother Witch", "Night Witch", "Sparky", "Zappies"]
EVENT = ["Santa Hog Rider", "Super Ice Golem", "Super Lava Hound", "Raging Prince", "Super Mini P.E.K.K.A", "Super Archers", "Super Magic Archer",
         "Super Witch"]
NOT_ALONE = DRAFT_GAP + ["Super Mini P.E.K.K.A", "Super Archers", "Super Magic Archer", "Super Witch"]
FILLER = ["Rage", "Mirror", "Goblin Barrel"]          # none of these can defend a ground troop: the card under test must


def run(s):
    return advise.advise(s, KB, SCALE, {})


@pytest.mark.parametrize("name", POOL)
def test_every_card_has_a_non_default_profile_and_a_role(name):
    p = cl.profile(name, KB)
    assert p.source != "generic", name
    assert p.attack_role in cl.ROLE_VOCAB, name
    assert cl.play_style(name, KB), name
    if p.kind in ("troop", "champion"):
        assert p.unit_kind, name
        assert p.can_defend or p.is_wincon or p.buildings_only, name     # every troop either fights troops or is a win condition / tank


def test_the_draft_gap_and_event_cards_are_hand_set():
    for n in DRAFT_GAP + EVENT:
        assert n in cl.UNIT_KIND, n
    assert cl.profile("Sparky", KB).attack_role == "support_behind_tank"
    assert cl.profile("Night Witch", KB).attack_role == "support_behind_tank"
    assert cl.profile("Mother Witch", KB).attack_role == "support_behind_tank"
    assert cl.profile("Battle Healer", KB).attack_role == "support_behind_tank"
    assert cl.profile("Zappies", KB).attack_role == "support_behind_tank"           # anti-reset support
    assert cl.profile("Fisherman", KB).attack_role == "counter_push_only"           # defensive pull, then counter-push
    assert cl.profile("Goblin Demolisher", KB).attack_role == "defence_only"         # defensive splash
    assert cl.profile("Goblin Demolisher", KB).splash
    assert cl.profile("Santa Hog Rider", KB).is_wincon and cl.profile("Super Ice Golem", KB).unit_kind == "wc_heavy"
    assert cl.profile("Raging Prince", KB).attack_role == "bridge_pressure"


def test_support_cards_follow_a_tank():
    avail = {n: {"cost": cl.cost_of(n, KB)} for n in ("Sparky", "Night Witch", "Mother Witch", "Zappies", "Goblin Demolisher", "Fisherman")}
    order = cl.support_order(avail, "Giant", KB)
    for n in ("Sparky", "Night Witch", "Mother Witch", "Zappies"):
        assert n in order, n
    last_support = max(order.index(n) for n in ("Sparky", "Mother Witch", "Zappies"))
    for n in ("Goblin Demolisher", "Fisherman"):                               # defence / counter-push cards rank behind the real support
        assert n not in order or order.index(n) > order.index("Sparky"), (n, order)
    assert last_support < order.index("Fisherman") if "Fisherman" in order else True


@pytest.mark.parametrize("card", NOT_ALONE)
def test_support_card_is_never_sent_alone(card):
    a = run(state(9.0, [card, "Musketeer", "Zap", "Cannon"], t=100.0))
    assert a["action"] == "hold" or card not in [p["card"] for p in a["plan"]], a


@pytest.mark.parametrize("card", DRAFT_GAP + ["Super Mini P.E.K.K.A", "Super Archers", "Super Magic Archer", "Super Witch", "Raging Prince"])
def test_card_defends_when_attacked(card):
    a = run(state(9.0, [card] + FILLER, typed("Knight", (170, 470)), t=100.0))
    assert a["action"] == "play", a
    p = a["plan"][0]
    assert p["card"] == card and p["lane"] == "left", a
    col, row = T.ref_to_tile(*p["to_ref"])
    assert row >= T.FIRST_OWN_ROW and col < 9, (col, row)                      # our half, the attacked lane


def test_event_win_conditions_still_attack():
    a = run(state(9.0, ["Santa Hog Rider", "Musketeer", "Zap", "Cannon"], t=100.0))
    assert a["action"] == "play" and a["plan"][0]["card"] == "Santa Hog Rider"
