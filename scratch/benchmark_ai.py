import os
import sys
import time
sys.path.insert(0, os.path.abspath("."))
import cv2
import numpy as np
import traceback

# Import detectors
try:
    from backend.app.detectors.face import FaceDetector
    face_det_available = True
except Exception as e:
    face_det_available = False
    face_det_error = str(e)

try:
    from backend.app.detectors.phone import PhoneDetector
    phone_det_available = True
except Exception as e:
    phone_det_available = False
    phone_det_error = str(e)

from backend.app.detectors.pose import matrix_to_euler_angles
from backend.app.detectors.gaze import compute_gaze_ratio
from backend.app.scoring import SessionScorer
from backend.app.config import config

print("=== DETECTOR LOAD AUDIT ===")
print(f"FaceDetector: {'LOADED' if face_det_available else 'FAILED: ' + face_det_error}")
print(f"PhoneDetector (YOLOv8): {'LOADED' if phone_det_available else 'FAILED: ' + phone_det_error}")

# Benchmark Latency & Precision
h, w = 480, 640
img_no_face = np.zeros((h, w, 3), dtype=np.uint8)
np.random.seed(42)
img_noise = np.random.randint(0, 256, (h, w, 3), dtype=np.uint8)

results = {}

# Test FaceDetector
if face_det_available:
    try:
        fd = FaceDetector("models/face_landmarker.task")
        t0 = time.perf_counter()
        for _ in range(10):
            fc, lm, mat = fd.detect(img_no_face)
        t_no_face = (time.perf_counter() - t0) / 10.0
        
        t0 = time.perf_counter()
        for _ in range(10):
            fc_n, lm_n, mat_n = fd.detect(img_noise)
        t_noise = (time.perf_counter() - t0) / 10.0

        results["face_missing"] = {
            "load": "SUCCESS",
            "latency_ms": round(t_no_face * 1000, 2),
            "no_face_detected_properly": (fc == 0 and fc_n == 0),
            "false_positive_on_noise": fc_n > 0
        }
    except Exception as e:
        results["face_missing"] = {"load": "FAILED", "error": str(e)}

# Test PhoneDetector
if phone_det_available:
    try:
        pd = PhoneDetector(conf=0.5)
        t0 = time.perf_counter()
        for _ in range(5):
            det_blank = pd.detect(img_no_face)
        t_phone = (time.perf_counter() - t0) / 5.0

        det_noise = pd.detect(img_noise)

        results["phone_detection"] = {
            "load": "SUCCESS",
            "latency_ms": round(t_phone * 1000, 2),
            "false_positive_blank": det_blank,
            "false_positive_noise": det_noise
        }
    except Exception as e:
        results["phone_detection"] = {"load": "FAILED", "error": str(e)}

# Test Pose matrix math
try:
    mat_straight = np.eye(4)
    y, p, r = matrix_to_euler_angles(mat_straight)
    
    angle_rad = np.radians(45.0)
    mat_turned = np.array([
        [np.cos(angle_rad), 0, np.sin(angle_rad), 0],
        [0, 1, 0, 0],
        [-np.sin(angle_rad), 0, np.cos(angle_rad), 0],
        [0, 0, 0, 1]
    ])
    y_turn, p_turn, r_turn = matrix_to_euler_angles(mat_turned)
    results["pose_math"] = {
        "load": "SUCCESS",
        "straight_yaw": round(y, 2),
        "turned_yaw": round(y_turn, 2),
        "accurate": abs(y_turn - 45.0) < 1.0
    }
except Exception as e:
    results["pose_math"] = {"load": "FAILED", "error": str(e)}

# Test Gaze math
try:
    class DummyLandmark:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    dummy_lms = {
        33: DummyLandmark(0.3, 0.5),
        133: DummyLandmark(0.5, 0.5),
        468: DummyLandmark(0.4, 0.5),
        362: DummyLandmark(0.6, 0.5),
        263: DummyLandmark(0.8, 0.5),
        473: DummyLandmark(0.7, 0.5)
    }
    g_h, _ = compute_gaze_ratio(dummy_lms, 640, 480)

    dummy_lms_shifted = {
        33: DummyLandmark(0.3, 0.5),
        133: DummyLandmark(0.5, 0.5),
        468: DummyLandmark(0.48, 0.5),
        362: DummyLandmark(0.6, 0.5),
        263: DummyLandmark(0.8, 0.5),
        473: DummyLandmark(0.78, 0.5)
    }
    g_h_shift, _ = compute_gaze_ratio(dummy_lms_shifted, 640, 480)

    results["gaze_math"] = {
        "load": "SUCCESS",
        "center_ratio": round(g_h, 3),
        "shifted_ratio": round(g_h_shift, 3),
        "detects_shift": g_h_shift > g_h
    }
except Exception as e:
    results["gaze_math"] = {"load": "FAILED", "error": str(e)}

import json
print("\n=== BENCHMARK RESULTS ===")
print(json.dumps(results, indent=2))
