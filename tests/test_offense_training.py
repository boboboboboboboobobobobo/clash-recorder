"""Offline tests of response labels and the offensive Q-network export."""
import random
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import offense_probes as op
import train_offense_q as train
from crsim.variant import Variant


def test_reply_rollout_leaves_match_and_random_draws_alone():
    a = op.sp.Arena(record=True)
    a.variant = Variant(9)
    a.elixir = [9.,9.]
    hand = op.sp.Hand(op.sp.ARCHETYPES["bot"], random.Random(7))
    bot = op.sp.Bot("bot", random.Random(20), 4, punish=True)
    deck = hand.hand.copy() + hand.queue.copy()
    before = (bot.rng.getstate(), a.variant.rng.getstate())
    p = {"card":"Knight", "x":170, "y":420}
    y = op.reply_probe(a, bot, hand, .55, p, (.2,-.1))
    np.testing.assert_array_equal(y, op.reply_probe(a,bot,hand,.55,p,(.2,-.1)))
    assert before == (bot.rng.getstate(), a.variant.rng.getstate())
    assert hand.hand+hand.queue == deck
    assert a.t == 0 and not a.events and a.elixir == [9.,9.]
    assert bot.react_at is None and bot.push_t is None
    a.elixir[0] = 0.
    assert op.reply_probe(a,bot,hand,.55,p,(0.,0.)) is None


def test_damage_and_tower_credit_are_relative_to_wait():
    x = np.zeros((5,74))
    x[[0,3],30] = 1
    y = np.zeros((5,10))
    y[:,6] = [.2,.8,.1,1.,.9]
    y[1,9] = 1.
    y[4,5] = .3
    t = train.targets(x,y)
    np.testing.assert_allclose(t[:,0],np.array([0,.6,-.1,0,-.1])*.68)
    assert t[1,1] == pytest.approx(.70)
    assert t[4,3] == pytest.approx(-.12)
    assert not t[[0,3]].any()


def test_folding_preserves_individual_normalizations():
    rng = np.random.default_rng(9)
    def arr(*shape):
        return rng.normal(0,.1,shape).astype(np.float32)
    x = arr(33,74)
    base = dict(mu=arr(74),sd=abs(arr(74))+.1,W0=arr(74,8),W1=arr(8,6),W2=arr(6,1),
                b0=arr(8),b1=arr(6),b2=arr(1),B_mu=arr(56),B_sd=abs(arr(56))+.2,
                B_W0=arr(56,1),B_b0=arr(1))
    parts = []
    mix = [.88,.25,.34,.05]
    correction = {k:v for k,v in base.items() if not k.startswith("B_")}
    pred = train.q.forward(base,x) - .2*train.q.forward(correction,x)
    for _ in range(2):
        params = [arr(74,6),arr(6,5),arr(5,4),arr(6),arr(5),arr(4)]
        mu,sd = arr(74),abs(arr(74))+.04
        parts.append((params,mu,sd))
        h = np.maximum(0, ((x-mu)/sd) @ params[0] + params[3])
        z = np.maximum(0, h @ params[1] + params[4])
        pred += ((z @ params[2] + params[5]) @ mix)/2
    net = train.merge(base,parts,mix,.66,.80)
    np.testing.assert_allclose(train.q.forward(net,x),pred,atol=1e-5)
    assert net["wait_bias"] == pytest.approx(.66)
