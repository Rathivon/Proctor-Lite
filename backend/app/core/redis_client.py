"""
Memory-bounded Redis + TTL Cache & Throttler for ProctorLite.
Uses Upstash Redis (rediss://) when configured and reachable; falls back gracefully
to a capped OrderedDict (max MAX_LIVE_FRAMES_RAM entries) for local/pytest runs so
512 MB Render containers never suffer unbounded RAM growth.
"""
import json
import os
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

from backend.app.config import settings

try:
    import redis  # type: ignore
except ImportError:
    redis = None  # type: ignore


class BoundedCacheManager:
    def __init__(self) -> None:
        self._client = None
        self._client_url: Optional[str] = None
        self._redis_disabled_until: float = 0.0

        # Memory-bounded in-process fallbacks: key -> (value, expires_at)
        self._frames: "OrderedDict[str, Tuple[str, Optional[str], float]]" = OrderedDict()
        self._throttles: "OrderedDict[str, float]" = OrderedDict()
        self._student_tokens: "OrderedDict[str, Tuple[Dict[str, Any], float]]" = OrderedDict()

    def _get_redis(self):
        if redis is None or os.getenv("PYTEST_CURRENT_TEST"):
            return None
        url = (os.getenv("REDIS_URL") or settings.REDIS_URL or "").strip()
        if not url:
            return None
        now = time.time()
        if now < self._redis_disabled_until:
            return None
        if self._client is not None and self._client_url == url:
            return self._client
        try:
            client = redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=2.5,
                socket_timeout=2.5,
                retry_on_timeout=False,
                max_connections=8,
            )
            client.ping()
            self._client = client
            self._client_url = url
            return self._client
        except Exception:
            # Back off 60s before retrying Redis so slow networks don't stall API requests
            self._client = None
            self._redis_disabled_until = now + 60.0
            return None

    # ------------------------------------------------------------------
    # Live Webcam Frames (strict TTL = LIVE_FRAME_TTL_SECONDS)
    # ------------------------------------------------------------------
    def _prune_frames(self, now: float) -> None:
        expired = [k for k, (_, _, exp) in self._frames.items() if exp <= now]
        for k in expired:
            self._frames.pop(k, None)
        cap = max(10, int(settings.MAX_LIVE_FRAMES_RAM))
        while len(self._frames) > cap:
            self._frames.popitem(last=False)

    def set_live_frame(self, session_id: str, frame_b64: str, tenant_id: Optional[str] = None) -> None:
        ttl = max(5, int(settings.LIVE_FRAME_TTL_SECONDS))
        now = time.time()
        self._prune_frames(now)
        self._frames[session_id] = (frame_b64, tenant_id, now + ttl)
        self._frames.move_to_end(session_id)

        r = self._get_redis()
        if r is not None:
            try:
                payload = json.dumps({"frame": frame_b64, "tenant_id": tenant_id})
                r.set(f"proctor:frame:{session_id}", payload, ex=ttl)
                r.zadd("proctor:frame_idx", {session_id: now + ttl})
                r.zremrangebyscore("proctor:frame_idx", "-inf", now)
            except Exception:
                pass

    def get_live_frame(self, session_id: str) -> Optional[str]:
        now = time.time()
        self._prune_frames(now)
        entry = self._frames.get(session_id)
        if entry and entry[2] > now:
            return entry[0]

        r = self._get_redis()
        if r is not None:
            try:
                raw = r.get(f"proctor:frame:{session_id}")
                if raw:
                    data = json.loads(raw)
                    return data.get("frame")
            except Exception:
                pass
        return None

    def get_all_live_frames(self, tenant_id: Optional[str] = None) -> Dict[str, str]:
        now = time.time()
        self._prune_frames(now)
        result: Dict[str, str] = {}
        for sid, (frame, tid, exp) in self._frames.items():
            if exp > now and (not tenant_id or not tid or tid == tenant_id):
                result[sid] = frame

        r = self._get_redis()
        if r is not None and not result:
            try:
                r.zremrangebyscore("proctor:frame_idx", "-inf", now)
                active_ids = r.zrange("proctor:frame_idx", 0, max(10, int(settings.MAX_LIVE_FRAMES_RAM)) - 1)
                if active_ids:
                    keys = [f"proctor:frame:{sid}" for sid in active_ids]
                    vals = r.mget(keys)
                    for sid, raw in zip(active_ids, vals):
                        if not raw:
                            continue
                        data = json.loads(raw)
                        if not tenant_id or not data.get("tenant_id") or data.get("tenant_id") == tenant_id:
                            result[sid] = data.get("frame", "")
            except Exception:
                pass
        return result

    def delete_live_frame(self, session_id: str) -> None:
        self._frames.pop(session_id, None)
        r = self._get_redis()
        if r is not None:
            try:
                r.delete(f"proctor:frame:{session_id}")
                r.zrem("proctor:frame_idx", session_id)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Distributed Violation Throttle Cooldowns
    # ------------------------------------------------------------------
    def allow_throttled_event(self, session_id: str, event_type: str, cooldown_secs: float) -> bool:
        cd = max(1.0, float(cooldown_secs))
        cache_key = f"{session_id}:{event_type}"
        r = self._get_redis()
        if r is not None:
            try:
                acquired = r.set(f"proctor:throttle:{cache_key}", "1", nx=True, ex=max(1, int(round(cd))))
                return bool(acquired)
            except Exception:
                pass

        now = time.time()
        # Keep local throttle table bounded to prevent unbounded RAM growth
        if len(self._throttles) > 500:
            expired = [k for k, exp in self._throttles.items() if exp <= now]
            for k in expired:
                self._throttles.pop(k, None)
            while len(self._throttles) > 500:
                self._throttles.popitem(last=False)

        exp = self._throttles.get(cache_key, 0.0)
        if now >= exp:
            self._throttles[cache_key] = now + cd
            self._throttles.move_to_end(cache_key)
            return True
        return False

    def reset_throttle_session(self, session_id: str) -> None:
        prefix = f"{session_id}:"
        for k in [k for k in self._throttles if k.startswith(prefix)]:
            self._throttles.pop(k, None)

    # ------------------------------------------------------------------
    # Bounded Student Session Tokens (auto-expire after ACCESS_TOKEN_EXPIRE_MINUTES)
    # ------------------------------------------------------------------
    def set_student_token(self, token: str, student_data: Dict[str, Any]) -> None:
        ttl = max(600, int(settings.ACCESS_TOKEN_EXPIRE_MINUTES) * 60)
        now = time.time()
        while len(self._student_tokens) > 2000:
            self._student_tokens.popitem(last=False)
        self._student_tokens[token] = (student_data, now + ttl)
        self._student_tokens.move_to_end(token)

        r = self._get_redis()
        if r is not None:
            try:
                r.set(f"proctor:stoken:{token}", json.dumps(student_data), ex=ttl)
            except Exception:
                pass

    def get_student_token(self, token: str) -> Optional[Dict[str, Any]]:
        now = time.time()
        entry = self._student_tokens.get(token)
        if entry:
            if entry[1] > now:
                return entry[0]
            self._student_tokens.pop(token, None)

        r = self._get_redis()
        if r is not None:
            try:
                raw = r.get(f"proctor:stoken:{token}")
                if raw:
                    data = json.loads(raw)
                    self._student_tokens[token] = (data, now + 300)
                    return data
            except Exception:
                pass
        return None

    def prune_expired_memory(self) -> Dict[str, int]:
        now = time.time()
        frames_before = len(self._frames)
        self._prune_frames(now)
        throttles_before = len(self._throttles)
        for k in [k for k, exp in self._throttles.items() if exp <= now]:
            self._throttles.pop(k, None)
        tokens_before = len(self._student_tokens)
        for k in [k for k, (_, exp) in self._student_tokens.items() if exp <= now]:
            self._student_tokens.pop(k, None)
        return {
            "frames_pruned": max(0, frames_before - len(self._frames)),
            "throttles_pruned": max(0, throttles_before - len(self._throttles)),
            "tokens_pruned": max(0, tokens_before - len(self._student_tokens)),
        }

    def ping_status(self) -> str:
        if not (os.getenv("REDIS_URL") or settings.REDIS_URL):
            return "in_memory_bounded"
        r = self._get_redis()
        return "connected" if r is not None else "fallback_in_memory"


cache_manager = BoundedCacheManager()
