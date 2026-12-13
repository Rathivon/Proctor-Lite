import os
import time
import base64
import re
import cv2
import numpy as np
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple, Dict, Any, List

from backend.app.config import settings
from backend.app.core.redis_client import cache_manager
from backend.app.core.storage import evidence_storage

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
_DEFAULT_EVIDENCE_DIR = "/tmp/proctorlite_data/evidence" if _IS_VERCEL else os.path.join(_BASE_DIR, "evidence")
EVIDENCE_DIR = os.getenv("EVIDENCE_DIR", _DEFAULT_EVIDENCE_DIR)
MAX_SESSION_BYTES = 50 * 1024 * 1024  # 50 MB limit
RETENTION_DAYS = settings.RETENTION_DAYS_EVIDENCE

# Load OpenCV Haar Cascades (compatible across OpenCV 4.x / 5.x headless wheels)
def _load_haar_cascade(xml_name: str):
    cascade_cls = getattr(cv2, "CascadeClassifier", None)
    if cascade_cls is None:
        objdetect = getattr(cv2, "objdetect", None)
        cascade_cls = getattr(objdetect, "CascadeClassifier", None) if objdetect is not None else None
    haarcascades_dir = getattr(getattr(cv2, "data", None), "haarcascades", "")
    if cascade_cls is None or not haarcascades_dir:
        return None
    path = os.path.join(haarcascades_dir, xml_name)
    if not os.path.exists(path):
        return None
    try:
        classifier = cascade_cls(path)
        return classifier if not classifier.empty() else None
    except Exception:
        return None


def _detect_faces(classifier, gray_frame: np.ndarray, **kwargs):
    if classifier is None:
        return ()
    return classifier.detectMultiScale(gray_frame, **kwargs)


frontal_cascade = _load_haar_cascade("haarcascade_frontalface_default.xml")
profile_cascade = _load_haar_cascade("haarcascade_profileface.xml")

def sanitize_filename(name: str) -> str:
    return re.sub(r'[^a-zA-Z0-9_\-.]', '_', name)

def ensure_evidence_dir(session_id: str) -> str:
    safe_session = sanitize_filename(session_id)
    session_dir = os.path.join(EVIDENCE_DIR, safe_session)
    os.makedirs(session_dir, exist_ok=True)
    return session_dir

def get_session_storage_size(session_id: str) -> int:
    return evidence_storage.get_prefix_size_bytes(sanitize_filename(session_id))

def decode_base64_frame(base64_str: str) -> Optional[np.ndarray]:
    """Decodes base64 string to OpenCV BGR image matrix, resized to 640x480."""
    try:
        if "," in base64_str:
            base64_str = base64_str.split(",", 1)[1]
        img_bytes = base64.b64decode(base64_str)
        nparr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        img_resized = cv2.resize(img, (640, 480))
        return img_resized
    except Exception:
        return None

def decode_base64_screenshot(base64_str: str, max_dim: int = 1280) -> Optional[np.ndarray]:
    """Decodes base64 screenshot maintaining high visual resolution for inspection."""
    try:
        if "," in base64_str:
            base64_str = base64_str.split(",", 1)[1]
        img_bytes = base64.b64decode(base64_str)
        nparr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        h, w = img.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            img = cv2.resize(img, (int(w * scale), int(h * scale)))
        return img
    except Exception:
        return None

def save_screenshot_evidence(session_id: str, base64_str: str, event_type: str = "tab_switch") -> Optional[str]:
    """Saves high-res screenshot image to session evidence store."""
    frame = decode_base64_screenshot(base64_str)
    if frame is None:
        return None
    return save_evidence_image(session_id, frame, event_type)

def save_evidence_image(session_id: str, frame: np.ndarray, event_type: str) -> Optional[str]:
    """Saves JPEG frame image with quality 70 to R2/local store if session size < 50MB."""
    safe_session = sanitize_filename(session_id)
    if get_session_storage_size(safe_session) >= MAX_SESSION_BYTES:
        return None  # Storage quota reached

    timestamp_str = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    filename = f"{timestamp_str}_{sanitize_filename(event_type)}.jpg"

    # Encode as JPEG with quality 70 and release buffer promptly
    success, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
    if not success:
        return None
    raw_bytes = buffer.tobytes()
    del buffer

    return evidence_storage.put_bytes(f"{safe_session}/{filename}", raw_bytes, content_type="image/jpeg")

def cleanup_old_evidence(days: int = RETENTION_DAYS):
    """Deletes evidence files older than specified days from local disk and Cloudflare R2."""
    return evidence_storage.cleanup_old_objects(days=days)

class ViolationThrottler:
    """Throttles and deduplicates continuous violation events using Redis TTL (or bounded RAM fallback)."""
    def __init__(self, default_cooldown: float = 8.0):
        self.default_cooldown = default_cooldown

    def should_record(self, session_id: str, event_type: str, cooldown_secs: Optional[float] = None) -> bool:
        cd = cooldown_secs if cooldown_secs is not None else self.default_cooldown
        return cache_manager.allow_throttled_event(session_id, event_type, cd)

    def reset_session(self, session_id: str):
        cache_manager.reset_throttle_session(session_id)

violation_throttler = ViolationThrottler(default_cooldown=8.0)

def verify_face_against_anchor(frame: np.ndarray, anchor_data: Dict[str, Any], min_correlation: float = 0.35) -> Tuple[bool, float, str]:
    """
    Compares detected face in frame with enrolled biometric baseline anchor.
    Returns (matches_bool, correlation_score, detail_message).
    """
    if frame is None or not anchor_data or "histogram" not in anchor_data:
        return True, 1.0, "No enrolled biometric anchor available for comparison"

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    faces = _detect_faces(frontal_cascade, gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))

    if len(faces) == 0:
        return False, 0.0, "No face visible in frame to verify against enrolled anchor"

    # Take primary face (largest area)
    largest_face = max(faces, key=lambda b: b[2] * b[3])
    (x, y, w, h) = largest_face
    face_crop = gray[y:y+h, x:x+w]
    face_resized = cv2.resize(face_crop, (64, 64))

    current_hist = cv2.calcHist([face_resized], [0], None, [32], [0, 256])
    current_hist = cv2.normalize(current_hist, current_hist)

    anchor_hist = np.array(anchor_data["histogram"], dtype=np.float32).reshape(-1, 1)
    correlation = float(cv2.compareHist(current_hist, anchor_hist, cv2.HISTCMP_CORREL))

    if correlation < min_correlation:
        return False, correlation, f"Biometric mismatch: facial correlation {correlation:.2f} is below identity threshold {min_correlation:.2f}"
    
    return True, correlation, f"Biometric features match enrolled candidate anchor (correlation {correlation:.2f})"

class TemporalConfirmationGate:
    """
    Enforces Human-in-the-Loop confirmation gate:
    Requires N >= 3 positive detections within M = 5.0 seconds before escalating to NEEDS_REVIEW.
    Never issues automated academic disqualification.
    """
    def __init__(self, required_detections: int = 3, window_seconds: float = 5.0):
        self.required_detections = required_detections
        self.window_seconds = window_seconds
        self.detection_timestamps: Dict[str, Dict[str, List[float]]] = {}

    def register_detection(self, session_id: str, violation_type: str, now: Optional[float] = None) -> bool:
        if now is None:
            now = time.time()
        if len(self.detection_timestamps) > 250 and session_id not in self.detection_timestamps:
            # Evict oldest session tracking entry to cap RAM on small containers
            oldest = next(iter(self.detection_timestamps))
            self.detection_timestamps.pop(oldest, None)
        if session_id not in self.detection_timestamps:
            self.detection_timestamps[session_id] = {}
        if violation_type not in self.detection_timestamps[session_id]:
            self.detection_timestamps[session_id][violation_type] = []

        timestamps = self.detection_timestamps[session_id][violation_type]
        cutoff = now - self.window_seconds
        timestamps = [t for t in timestamps if t >= cutoff]
        timestamps.append(now)
        self.detection_timestamps[session_id][violation_type] = timestamps

        return len(timestamps) >= self.required_detections

    def reset(self, session_id: str, violation_type: Optional[str] = None):
        if session_id in self.detection_timestamps:
            if violation_type:
                self.detection_timestamps[session_id].pop(violation_type, None)
            else:
                self.detection_timestamps.pop(session_id, None)

confirmation_gate = TemporalConfirmationGate(required_detections=3, window_seconds=5.0)

class HaarFaceAnalyzer:
    """Haar Cascade based face detector and biometric integrity analyzer for ProctorLite."""
    def __init__(self):
        self.consecutive_counts: Dict[str, Dict[str, int]] = {}

    def analyze_frame(
        self,
        session_id: str,
        frame: np.ndarray,
        anchor_data: Optional[Dict[str, Any]] = None
    ) -> List[Tuple[str, str, float, str]]:
        """
        Analyzes frame using OpenCV Haar Cascades and biometric comparison.
        Returns list of detected violations: [(event_type, severity, risk_weight, detail_description)]
        """
        if frame is None:
            return []

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.equalizeHist(gray)

        # Detect frontal faces
        frontal_faces = _detect_faces(
            frontal_cascade,
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(60, 60),
        )

        face_count = len(frontal_faces)
        violations = []

        if len(self.consecutive_counts) > 250 and session_id not in self.consecutive_counts:
            oldest = next(iter(self.consecutive_counts))
            self.consecutive_counts.pop(oldest, None)
        if session_id not in self.consecutive_counts:
            self.consecutive_counts[session_id] = {
                "no_face": 0,
                "multi_face": 0,
                "head_turn": 0,
                "face_mismatch": 0
            }
        counts = self.consecutive_counts[session_id]

        if face_count == 0:
            # Check profile face to distinguish turned head from completely missing
            profile_faces = _detect_faces(
                profile_cascade,
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(60, 60),
            )
            if len(profile_faces) > 0:
                counts["head_turn"] += 1
                counts["no_face"] = 0
                counts["multi_face"] = 0
                if counts["head_turn"] >= 2:
                    violations.append(("head_turn", "medium", 2.0, "Head turned away from camera detected"))
            else:
                counts["no_face"] += 1
                counts["head_turn"] = 0
                counts["multi_face"] = 0
                if counts["no_face"] >= 2:
                    violations.append(("no_face", "high", 3.0, "No candidate face detected in frame"))
        elif face_count > 1:
            counts["multi_face"] += 1
            counts["no_face"] = 0
            counts["head_turn"] = 0
            if counts["multi_face"] >= 2:
                violations.append(("multi_face", "high", 5.0, f"Multiple faces ({face_count}) detected in frame"))
        else:
            # Single face detected - check if face position/alignment indicates extreme turn
            (x, y, w, h) = frontal_faces[0]
            frame_h, frame_w = frame.shape[:2]

            # Check if face is at extreme edges (out of frame threshold)
            if x < 20 or (x + w) > (frame_w - 20) or y < 10 or (y + h) > (frame_h - 10):
                counts["head_turn"] += 1
                if counts["head_turn"] >= 2:
                    violations.append(("head_turn", "medium", 2.0, "Candidate face out of central frame area"))
            else:
                # Reset counters on normal single face
                counts["no_face"] = 0
                counts["multi_face"] = 0
                counts["head_turn"] = 0

            # Biometric anchor comparison if anchor is supplied
            if anchor_data and "histogram" in anchor_data:
                matched, corr, msg = verify_face_against_anchor(frame, anchor_data)
                if not matched:
                    counts["face_mismatch"] = counts.get("face_mismatch", 0) + 1
                    if counts["face_mismatch"] >= 2:
                        violations.append(("face_mismatch", "high", 8.0, msg))
                else:
                    counts["face_mismatch"] = 0

        # Secondary Device / Phone Detection with Temporal Confirmation Gate
        if phone_detector is not None:
            try:
                if phone_detector.detect(frame):
                    is_confirmed = confirmation_gate.register_detection(session_id, "phone_detected")
                    if is_confirmed:
                        violations.append((
                            "phone_detected",
                            "high",
                            15.0,
                            "Confirmed secondary electronic device in frame (>=3 detections in 5s). Flagged for human proctor review."
                        ))
            except Exception:
                pass

        return violations

try:
    from backend.app.detectors.phone import PhoneDetector
    phone_detector = PhoneDetector()
except Exception:
    phone_detector = None

face_analyzer = HaarFaceAnalyzer()

def extract_face_anchor(frame: np.ndarray) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
    """
    Validates face photo during onboarding and extracts facial feature baseline.
    Returns (success, error_message, anchor_metadata).
    """
    if frame is None:
        return False, "Invalid image data", None

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    faces = _detect_faces(frontal_cascade, gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))

    if len(faces) == 0:
        return False, "No face detected in photo. Please ensure face is well-lit and directly facing camera.", None
    if len(faces) > 1:
        return False, f"Multiple faces ({len(faces)}) detected. Please ensure only candidate is visible in frame.", None

    (x, y, w, h) = faces[0]
    face_crop = gray[y:y+h, x:x+w]
    face_resized = cv2.resize(face_crop, (64, 64))

    # Calculate normalized 32-bin histogram as lightweight anchor descriptor
    hist = cv2.calcHist([face_resized], [0], None, [32], [0, 256])
    hist = cv2.normalize(hist, hist).flatten().tolist()

    anchor_data = {
        "box": [int(x), int(y), int(w), int(h)],
        "mean_intensity": float(np.mean(face_crop)),
        "std_intensity": float(np.std(face_crop)),
        "histogram": [round(float(val), 4) for val in hist],
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    return True, None, anchor_data

def release_session_detector_state(session_id: str) -> None:
    """Frees per-session CV counters, throttles, and confirmation windows on session end/disconnect."""
    face_analyzer.consecutive_counts.pop(session_id, None)
    confirmation_gate.reset(session_id)
    violation_throttler.reset_session(session_id)


def save_student_evidence(student_id: str, base64_str: str, file_type: str = "face") -> Optional[str]:
    """Saves student onboarding photo (face/id_card) to R2/local evidence store."""
    frame = decode_base64_screenshot(base64_str, max_dim=800) if file_type == "id_card" else decode_base64_frame(base64_str)
    if frame is None:
        return None

    safe_sid = sanitize_filename(student_id)
    filename = f"{sanitize_filename(file_type)}.jpg"

    success, buffer = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    if not success:
        return None
    raw_bytes = buffer.tobytes()
    del buffer

    return evidence_storage.put_bytes(f"students/{safe_sid}/{filename}", raw_bytes, content_type="image/jpeg")
