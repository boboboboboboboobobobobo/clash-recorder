"""Offline checks for continuing a single Q checkpoint."""
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import continue_q as c


def initial():
    rng=np.random.default_rng(7)
    def arr(*shape):
        return rng.normal(0,.15,shape).astype(np.float32)
    model=dict(wait_bias=np.float32(.69))
    for prefix,n,h in [("",74,16),("B_",56,12)]:
        for key,a in dict(mu=arr(n),sd=.2+abs(arr(n)),W0=arr(n,h),b0=arr(h),
                          W1=arr(h,8),b1=arr(8),W2=arr(8,1),b2=arr(1)).items():
            model[prefix+key]=a
    return model


def test_collapse_reproduces_current_scores():
    before=initial()
    folded=c.as_single(before)
    assert not any(k.startswith("B_") for k in folded)
    assert folded["W0"].shape==(74,28)
    x=np.random.default_rng(9).normal(size=(56,74)).astype(np.float32)
    np.testing.assert_allclose(c.q.forward(folded,x),c.q.forward(before,x),atol=1e-5)
    assert folded["wait_bias"]==before["wait_bias"]


def test_momentum_survives_disk_and_matches_uninterrupted_training(tmp_path):
    a=c.as_single(initial())
    x=np.ones((5,74),np.float32)
    y=np.ones(5,np.float32)
    c.step(a,x,y,.0001)
    p=tmp_path/"q.npz"
    np.savez(p,**a)
    b=c.as_single(c.q.load(p))
    c.step(a,x,-y,.0001)
    c.step(b,x,-y,.0001)
    assert b["updates"]==2
    for k in a:
        np.testing.assert_array_equal(a[k],b[k])


def test_saved_damage_is_relative_to_same_board():
    x,y=np.zeros((5,74)),np.zeros((5,10))
    x[[0,2],30]=1
    y[:,5]=[1.,.3,0.,.4,0.]
    y[4,1]=.1
    a=c.advantage(x,y,False)
    assert a[0]==0 and a[2]==0 and a[1]>0 and a[3]<0 and a[4]>0
    y[:,5]=0.
    np.testing.assert_array_equal(c.advantage(x,y,False),np.zeros(5))


def test_preserve_installed_when_evidence_is_weak():
    base=dict(their_tower_lost=4000,games=612,stalls=0,wins=506,our_tower_lost=1450,lost_tower=126)
    good=dict(base,wins=524,our_tower_lost=1324,lost_tower=108)
    assert c.improved(base,good)
    for change in [dict(wins=500),dict(wins=517),dict(our_tower_lost=1500),dict(lost_tower=141),dict(stalls=1),dict(their_tower_lost=3400),dict(games=25)]:
        assert not c.improved(base,dict(good,**change))


def test_preventing_a_crown_has_value_separate_from_hp():
    x,y=np.zeros((3,74)),np.zeros((3,10))
    x[0,30]=1
    y[0,5]=.05
    y[:,8]=[1.,1.,0.]
    a=c.advantage(x,y,False)
    assert a[2]>a[1]>a[0]


def test_calibration_excludes_urgent_boards():
    a=c.as_single(initial())
    b=c.as_single(initial())
    x=np.ones((8,74),np.float32)
    x[1::2,30]=0
    x[1::2,1]=np.array([0.,.1,.3,.8])
    y=np.zeros((8,10))
    y[6,5]=.6
    a["wait_bias"]=np.median(c.wait_margins(a,x[:6]))
    b["b0"]+=.1
    ref=c.calibrate(a,b,x[:6],y[:6])
    assert ref==c.calibrate(a,b,x,y)
