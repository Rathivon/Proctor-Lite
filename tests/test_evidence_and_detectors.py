import pytest
import os
import tempfile
import base64
import cv2
import numpy as np
from backend.app.evidence import (
    decode_base64_frame, save_evidence_image, HaarFaceAnalyzer,
    sanitize_filename, ensure_evidence_dir, cleanup_old_evidence
)

def test_sanitize_filename():
    assert sanitize_filename("test/session#1") == "test_session_1"
    assert sanitize_filename("valid-name_123.jpg") == "valid-name_123.jpg"

def test_decode_base64_frame():
    # Create a small dummy image in BGR
    img = np.zeros((100, 100, 3), dtype=np.uint8)
    _, buffer = cv2.imencode(".jpg", img)
    b64_str = base64.b64encode(buffer).decode("utf-8")
    
    # Test decoding with prefix
    data_uri = f"data:image/jpeg;base64,{b64_str}"
    decoded = decode_base64_frame(data_uri)
    assert decoded is not None
    assert decoded.shape == (480, 640, 3)

    # Test invalid base64
    assert decode_base64_frame("invalid_base64_string") is None

def test_save_evidence_image():
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    session_id = "test_evidence_session"
    path = save_evidence_image(session_id, img, "no_face")
    assert path is not None
    assert path.startswith("/evidence/test_evidence_session/")

def test_haar_face_analyzer_empty_frame():
    analyzer = HaarFaceAnalyzer()
    assert analyzer.analyze_frame("session_1", None) == []

    # Test black frame (no face)
    black_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    # First frame increases count
    analyzer.analyze_frame("session_1", black_frame)
    # Second frame triggers violation
    violations = analyzer.analyze_frame("session_1", black_frame)
    assert len(violations) == 1
    assert violations[0][0] == "no_face"

def test_cleanup_old_evidence():
    # Call cleanup_old_evidence to verify it executes cleanly without errors
    cleanup_old_evidence(days=30)
