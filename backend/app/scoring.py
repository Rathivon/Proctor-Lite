from collections import deque
from typing import Dict, Any, List, Optional
from backend.app.config import config

class SessionScorer:
    def __init__(self, cfg=config):
        self.cfg = cfg
        self.suspicion_score: float = 0.0
        self.start_ts: Optional[float] = None
        
        # Calibration baselines
        self.is_calibrated: bool = False
        self.baseline_yaw: float = 0.0
        self.baseline_pitch: float = 0.0
        self.baseline_gaze_h: float = 0.5
        
        self._calib_yaws: List[float] = []
        self._calib_pitches: List[float] = []
        self._calib_gazes: List[float] = []

        # History window for smoothing
        self.history: deque = deque(maxlen=self.cfg.smoothing_window)

        # Active timestamps for duration tracking
        self.active_since: Dict[str, Optional[float]] = {
            "face_absent": None,
            "multi_face": None,
            "head_turn": None,
            "off_screen_gaze": None,
            "phone_usage": None
        }

        # Cooldown timestamps
        self.last_triggered: Dict[str, float] = {
            "face_absent": -1e9,
            "multi_face": -1e9,
            "head_turn": -1e9,
            "off_screen_gaze": -1e9,
            "phone_usage": -1e9
        }

    @property
    def flagged(self) -> bool:
        return self.suspicion_score >= self.cfg.flag_threshold

    def update(self, timestamp: float, obs: Dict[str, Any]) -> List[Dict[str, Any]]:
        if self.start_ts is None:
            self.start_ts = timestamp

        # Calibration phase
        if not self.is_calibrated:
            if obs.get("face_count", 0) == 1:
                if "yaw" in obs and obs["yaw"] is not None:
                    self._calib_yaws.append(obs["yaw"])
                if "pitch" in obs and obs["pitch"] is not None:
                    self._calib_pitches.append(obs["pitch"])
                if "gaze_h" in obs and obs["gaze_h"] is not None:
                    self._calib_gazes.append(obs["gaze_h"])

            if timestamp - self.start_ts >= self.cfg.calibration_seconds:
                if self._calib_yaws:
                    self.baseline_yaw = sum(self._calib_yaws) / len(self._calib_yaws)
                if self._calib_pitches:
                    self.baseline_pitch = sum(self._calib_pitches) / len(self._calib_pitches)
                if self._calib_gazes:
                    self.baseline_gaze_h = sum(self._calib_gazes) / len(self._calib_gazes)
                self.is_calibrated = True

            return []

        # Add to window history
        self.history.append(obs)

        # Compute instantaneous raw indicators
        raw_flags = self._evaluate_raw_indicators(obs)

        # Majority vote smoothing across window
        smoothed_flags = self._smooth_flags(raw_flags)

        # Process durations & cooldowns
        events = []
        duration_rules = {
            "face_absent": (self.cfg.face_absent_seconds, self.cfg.face_absent_weight),
            "multi_face": (self.cfg.multi_face_seconds, self.cfg.multi_face_weight),
            "head_turn": (self.cfg.head_turn_seconds, self.cfg.head_turn_weight),
            "off_screen_gaze": (self.cfg.gaze_seconds, self.cfg.gaze_weight),
            "phone_usage": (0.0, self.cfg.phone_weight)  # Phone consecutive frames handled directly
        }

        for beh, (req_dur, weight) in duration_rules.items():
            if smoothed_flags[beh]:
                if self.active_since[beh] is None:
                    self.active_since[beh] = timestamp

                dur = timestamp - self.active_since[beh]
                if dur >= req_dur:
                    if timestamp - self.last_triggered[beh] >= self.cfg.cooldown_seconds:
                        self.suspicion_score += weight
                        self.last_triggered[beh] = timestamp
                        self.active_since[beh] = None
                        events.append({
                            "behaviour": beh,
                            "ts": timestamp,
                            "score": self.suspicion_score
                        })
            else:
                self.active_since[beh] = None

        return events

    def _evaluate_raw_indicators(self, obs: Dict[str, Any]) -> Dict[str, bool]:
        face_count = obs.get("face_count", 0)

        # Face absent / Multi face
        face_absent = (face_count == 0)
        multi_face = (face_count > 1)

        # Head turn
        yaw = obs.get("yaw")
        pitch = obs.get("pitch")
        head_turn = False
        if face_count == 1 and yaw is not None and pitch is not None:
            dyaw = abs(yaw - self.baseline_yaw)
            dpitch = abs(pitch - self.baseline_pitch)
            if dyaw > self.cfg.head_turn_yaw_deg or dpitch > self.cfg.head_turn_pitch_deg:
                head_turn = True

        # Gaze
        gaze_h = obs.get("gaze_h")
        off_screen_gaze = False
        if face_count == 1 and gaze_h is not None:
            adjusted_gaze = gaze_h - (self.baseline_gaze_h - 0.5)
            if adjusted_gaze < self.cfg.gaze_h_low or adjusted_gaze > self.cfg.gaze_h_high:
                off_screen_gaze = True

        # Phone usage
        phone_usage = False
        phone_consec = self.cfg.phone_consecutive_frames
        recent_phones = [h.get("phone_detected", False) for h in list(self.history)[-phone_consec:]]
        if len(recent_phones) >= phone_consec and all(recent_phones):
            phone_usage = True

        return {
            "face_absent": face_absent,
            "multi_face": multi_face,
            "head_turn": head_turn,
            "off_screen_gaze": off_screen_gaze,
            "phone_usage": phone_usage
        }

    def _smooth_flags(self, raw_flags: Dict[str, bool]) -> Dict[str, bool]:
        window_raw = []
        for frame_obs in self.history:
            window_raw.append(self._evaluate_raw_indicators(frame_obs))

        smoothed = {}
        half_win = len(window_raw) / 2.0
        for beh in raw_flags.keys():
            count_true = sum(1 for f in window_raw if f[beh])
            smoothed[beh] = count_true > half_win
        return smoothed
