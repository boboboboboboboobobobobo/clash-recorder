"""Tests for offline tower counterfactuals and compatibility with the deployed scorer."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import tower_probes as tp
import train_tower_q as tq
from crsim.variant import Variant


def test_variant_and_game_unchanged_by_counterfactual():
    a = tp.sp.Arena(record=True)
    a.variant = Variant(25)
    a.elixir = [8.,8.]
    assert a.deploy_card(1,"Giant",3,14)
    rng, cache = a.variant.rng.getstate(), a.variant._cache.copy()
    bank, pending, damage = list(a.elixir), list(a.pending), list(a.tower_dmg)
    before = tp.probe(a,None,(0.,0.))
    played = tp.probe(a,dict(card="Knight",x=180,y=450),(0.,0.))
    np.testing.assert_array_equal(before,tp.probe(a,None,(0.,0.)))
    assert np.isfinite(played).all() and not np.array_equal(before,played)
    assert a.variant.rng.getstate()==rng and a.variant._cache==cache
    assert a.elixir==bank and a.pending==pending and a.tower_dmg==damage


def test_wait_anchor_per_board():
    x = np.zeros((5,74))
    x[[0,3],30] = 1
    y = np.zeros((5,10))
    y[:,5] = [1.0,.5,1.5,.1,0]
    y[1,6] = .2
    y[2,8] = 1
    labels = tq.targets(x,y)
    np.testing.assert_allclose(labels[:,0],[0,.275,-.275,0,.055])
    assert labels[1,1]==pytest.approx(.13) and labels[2,3]==-1
    assert not labels[[0,3]].any()


def test_reject_missing_wait(tmp_path):
    p = tmp_path/"bad.npz"
    np.savez(p,x=np.zeros((3,74)),t=[0,0,1],y=np.zeros((3,10)))
    with pytest.raises(ValueError, match="WAIT"):
        tq.load([p])


def test_reflection():
    x=np.arange(148).reshape(2,74)
    y=tq.reflect(x)
    assert y[0,3]==4 and y[1,56]==x[1,57]
    np.testing.assert_array_equal(x[:,30:56],y[:,30:56])
    np.testing.assert_array_equal(tq.reflect(y),x)


def test_saved_model_matches_independent_heads(tmp_path):
    rng=np.random.default_rng(50)
    x=rng.normal(size=(10,74)).astype(np.float32)
    mix=[.85,.2,.25,.4]
    base=dict(mu=np.zeros(56),sd=np.ones(56),W0=rng.normal(size=(56,1)),b0=np.zeros(1))
    pred=(x[:,:56]@base["W0"])[:,0]
    models=[]
    for _ in range(2):
        w=[rng.normal(0,.1,size=s).astype(np.float32) for s in [(74,64),(64,32),(32,4),64,32,4]]
        models.append((w,np.zeros(74,np.float32),np.ones(74,np.float32)))
        mid=np.maximum(0,x@w[0]+w[3])
        head=np.maximum(0,mid@w[1]+w[4])@w[2]+w[5]
        pred+=head@mix/2
    path=tmp_path/"candidate.npz"
    np.savez(path,**tq.export(models,base,mix,.5))
    np.testing.assert_allclose(tq.q.forward(tq.q.load(path),x),pred,atol=1e-5)


def test_mask_removes_only_air_observations():
    x = np.ones((2,74),np.float32)
    masked = tq.without_air_tags(x)
    assert not masked[:,[7,8,48,56,57,69,70]].any()
    assert (masked[:,[36,60,65,66,68,73]]==1).all()
    assert x.all()


def test_probe_labels_do_not_cross_end_of_regulation(tmp_path):
    p = tmp_path/"late.npz"
    x = np.zeros((6,74))
    x[::2,30] = 1
    np.savez(p,x=x,t=[167,167,170,170,184,184],y=np.zeros((6,10)))
    a,b = tq.load([p])
    assert a.shape==(2,74) and b.shape==(2,10)
