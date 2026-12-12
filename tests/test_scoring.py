import pytest
from backend.app.config import Config
from backend.app.scoring import SessionScorer

@pytest.fixture
def custom_cfg():
    return Config(
        calibration_seconds=2.0,
        face_absent_seconds=2.0,
        face_absent_weight=3.0,
        multi_face_seconds=2.0,
        multi_face_weight=5.0,
        head_turn_yaw_deg=30.0,
        head_turn_seconds=2.0,
        head_turn_weight=2.0,
        gaze_h_low=0.35,
        gaze_h_high=0.65,
        gaze_seconds=2.0,
        gaze_weight=1.5,
        phone_consecutive_frames=2,
        phone_weight=6.0,
        cooldown_seconds=5.0,
        smoothing_window=3
    )

def test_calibration_baseline(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    
    ts = 0.0
    for i in range(5):
        obs = {"face_count": 1, "yaw": 10.0, "pitch": 5.0, "gaze_h": 0.5}
        events = scorer.update(ts, obs)
        assert events == []
        assert not scorer.is_calibrated
        ts += 0.4
        
    events = scorer.update(2.1, {"face_count": 1, "yaw": 10.0, "pitch": 5.0, "gaze_h": 0.5})
    assert scorer.is_calibrated
    assert scorer.baseline_yaw == pytest.approx(10.0)
    assert scorer.baseline_pitch == pytest.approx(5.0)
    assert scorer.baseline_gaze_h == pytest.approx(0.5)

def calibrate_scorer(scorer, ts=0.0):
    for i in range(6):
        scorer.update(ts, {"face_count": 1, "yaw": 0.0, "pitch": 0.0, "gaze_h": 0.5})
        ts += 0.5
    assert scorer.is_calibrated
    return ts

def test_face_absent(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    ts = calibrate_scorer(scorer)
    
    events = []
    for _ in range(6):
        ev = scorer.update(ts, {"face_count": 0})
        events.extend(ev)
        ts += 0.5
        
    assert len(events) == 1
    assert events[0]["behaviour"] == "face_absent"
    assert events[0]["score"] == 3.0

def test_multi_face(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    ts = calibrate_scorer(scorer)
    
    events = []
    for _ in range(6):
        ev = scorer.update(ts, {"face_count": 2})
        events.extend(ev)
        ts += 0.5
        
    assert len(events) == 1
    assert events[0]["behaviour"] == "multi_face"
    assert events[0]["score"] == 5.0

def test_head_turn(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    ts = calibrate_scorer(scorer)
    
    events = []
    for _ in range(6):
        ev = scorer.update(ts, {"face_count": 1, "yaw": 45.0, "pitch": 0.0, "gaze_h": 0.5})
        events.extend(ev)
        ts += 0.5
        
    assert len(events) == 1
    assert events[0]["behaviour"] == "head_turn"
    assert events[0]["score"] == 2.0

def test_off_screen_gaze(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    ts = calibrate_scorer(scorer)
    
    events = []
    for _ in range(6):
        ev = scorer.update(ts, {"face_count": 1, "yaw": 0.0, "pitch": 0.0, "gaze_h": 0.1})
        events.extend(ev)
        ts += 0.5
        
    assert len(events) == 1
    assert events[0]["behaviour"] == "off_screen_gaze"
    assert events[0]["score"] == 1.5

def test_phone_usage(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    ts = calibrate_scorer(scorer)
    
    events = []
    for _ in range(4):
        ev = scorer.update(ts, {"face_count": 1, "phone_detected": True})
        events.extend(ev)
        ts += 0.5
        
    assert len(events) == 1
    assert events[0]["behaviour"] == "phone_usage"
    assert events[0]["score"] == 6.0

def test_cooldown(custom_cfg):
    scorer = SessionScorer(custom_cfg)
    ts = calibrate_scorer(scorer)
    
    events1 = []
    for _ in range(6):
        events1.extend(scorer.update(ts, {"face_count": 0}))
        ts += 0.5
    assert len(events1) == 1
    
    events2 = []
    for _ in range(6):
        events2.extend(scorer.update(ts, {"face_count": 0}))
        ts += 0.5
    assert len(events2) == 0
    
    ts += 5.5
    events3 = []
    for _ in range(6):
        events3.extend(scorer.update(ts, {"face_count": 0}))
        ts += 0.5
    assert len(events3) == 1
