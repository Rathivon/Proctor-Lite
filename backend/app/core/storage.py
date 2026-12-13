"""
Unified Object Storage Adapter (Cloudflare R2 / MinIO S3 + Local Disk Fallback).
Enforces bounded per-session size and batch age-based auto-deletion to stay
comfortably inside the Cloudflare R2 10 GB free plan.
"""
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional

from backend.app.config import settings

try:
    import boto3  # type: ignore
    from botocore.config import Config as BotoConfig  # type: ignore
except ImportError:
    boto3 = None  # type: ignore
    BotoConfig = None  # type: ignore


def _default_evidence_dir() -> str:
    env_dir = os.getenv("EVIDENCE_DIR")
    if env_dir:
        return env_dir
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV"):
        return "/tmp/proctorlite_data/evidence"
    return os.path.join(base_dir, settings.STORAGE_DIR or "evidence")


class EvidenceStorage:
    def __init__(self) -> None:
        self._s3_client = None
        self._s3_sig = None

    @property
    def evidence_dir(self) -> str:
        return _default_evidence_dir()

    @property
    def is_s3_enabled(self) -> bool:
        if os.getenv("PYTEST_CURRENT_TEST"):
            return (os.getenv("STORAGE_BACKEND") or "").strip().lower() == "s3"
        backend = (os.getenv("STORAGE_BACKEND") or settings.STORAGE_BACKEND or "local").strip().lower()
        return backend == "s3"

    def _s3_params(self) -> tuple[str, str, str, str]:
        endpoint = (os.getenv("S3_ENDPOINT") or settings.S3_ENDPOINT or "").strip().rstrip("/")
        access_key = (os.getenv("S3_ACCESS_KEY_ID") or settings.S3_ACCESS_KEY_ID or "").strip()
        secret_key = (os.getenv("S3_SECRET_ACCESS_KEY") or settings.S3_SECRET_ACCESS_KEY or "").strip()
        bucket = (os.getenv("S3_BUCKET_NAME") or settings.S3_BUCKET_NAME or settings.MINIO_BUCKET_NAME or "proctorlite-evidence").strip()

        # Cloudflare R2 dashboard copies sometimes include /<bucket> at the end of endpoint;
        # boto3 appends the bucket automatically, so strip any duplicate trailing /<bucket>.
        if endpoint and bucket and endpoint.endswith(f"/{bucket}"):
            endpoint = endpoint[: -(len(bucket) + 1)]

        if not endpoint and settings.MINIO_ENDPOINT:
            scheme = "https" if settings.MINIO_SECURE else "http"
            endpoint = f"{scheme}://{settings.MINIO_ENDPOINT}"
            access_key = access_key or (settings.MINIO_ACCESS_KEY or "")
            secret_key = secret_key or (settings.MINIO_SECRET_KEY or "")
        return endpoint, access_key, secret_key, bucket

    def _get_s3(self):
        if not self.is_s3_enabled or boto3 is None:
            return None, ""
        endpoint, access_key, secret_key, bucket = self._s3_params()
        if not endpoint or not access_key or not secret_key or not bucket:
            return None, ""
        sig = (endpoint, access_key, bucket)
        if self._s3_client is not None and self._s3_sig == sig:
            return self._s3_client, bucket
        try:
            client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                region_name=settings.S3_REGION or "auto",
                config=BotoConfig(signature_version="s3v4", connect_timeout=4, read_timeout=6, retries={"max_attempts": 2}),
            )
            self._s3_client = client
            self._s3_sig = sig
            return client, bucket
        except Exception:
            return None, ""

    def put_bytes(self, rel_key: str, data: bytes, content_type: str = "image/jpeg") -> str:
        clean_key = rel_key.lstrip("/").replace("\\", "/")
        client, bucket = self._get_s3()
        if client is not None:
            try:
                client.put_object(Bucket=bucket, Key=clean_key, Body=data, ContentType=content_type)
                return f"/evidence/{clean_key}"
            except Exception:
                # Fall back to local disk write so live exam captures never silently drop
                pass

        local_path = os.path.join(self.evidence_dir, clean_key)
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        with open(local_path, "wb") as f:
            f.write(data)
        return f"/evidence/{clean_key}"

    def get_bytes(self, rel_key: str) -> Optional[bytes]:
        clean_key = rel_key.lstrip("/")
        if clean_key.startswith("evidence/"):
            clean_key = clean_key[len("evidence/"):]
        local_path = os.path.join(self.evidence_dir, clean_key)
        if os.path.isfile(local_path):
            try:
                with open(local_path, "rb") as f:
                    return f.read()
            except OSError:
                return None

        client, bucket = self._get_s3()
        if client is not None:
            try:
                obj = client.get_object(Bucket=bucket, Key=clean_key.replace("\\", "/"))
                body = obj.get("Body")
                if body is not None:
                    try:
                        return body.read()
                    finally:
                        body.close()
            except Exception:
                return None
        return None

    def get_prefix_size_bytes(self, prefix: str) -> int:
        clean_prefix = prefix.strip("/").replace("\\", "/")
        total = 0
        local_dir = os.path.join(self.evidence_dir, clean_prefix)
        if os.path.isdir(local_dir):
            for root, _, files in os.walk(local_dir):
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass

        client, bucket = self._get_s3()
        if client is not None and total == 0:
            try:
                resp = client.list_objects_v2(Bucket=bucket, Prefix=f"{clean_prefix}/")
                for item in resp.get("Contents", []):
                    total += int(item.get("Size", 0))
            except Exception:
                pass
        return total

    def cleanup_old_objects(self, days: int, prefix: str = "") -> Dict[str, int]:
        """Deletes objects older than `days` from local disk and Cloudflare R2."""
        local_deleted = 0
        s3_deleted = 0
        cutoff_ts = time.time() - (max(1, int(days)) * 86400)
        cutoff_dt = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))

        target_dir = os.path.join(self.evidence_dir, prefix.strip("/")) if prefix else self.evidence_dir
        if os.path.isdir(target_dir):
            for root, dirs, files in os.walk(target_dir, topdown=False):
                for fname in files:
                    fpath = os.path.join(root, fname)
                    try:
                        if os.path.getmtime(fpath) < cutoff_ts:
                            os.remove(fpath)
                            local_deleted += 1
                    except OSError:
                        pass
                # Prune empty session/student directories so directory count stays clean
                if root != self.evidence_dir:
                    try:
                        if not os.listdir(root):
                            os.rmdir(root)
                    except OSError:
                        pass

        client, bucket = self._get_s3()
        if client is not None:
            try:
                paginator = client.get_paginator("list_objects_v2")
                list_kwargs = {"Bucket": bucket}
                if prefix:
                    list_kwargs["Prefix"] = prefix.lstrip("/")
                to_delete = []
                for page in paginator.paginate(**list_kwargs):
                    for obj in page.get("Contents", []):
                        last_mod = obj.get("LastModified")
                        if last_mod is not None and last_mod < cutoff_dt:
                            to_delete.append({"Key": obj["Key"]})
                            if len(to_delete) >= 1000:
                                client.delete_objects(Bucket=bucket, Delete={"Objects": to_delete})
                                s3_deleted += len(to_delete)
                                to_delete.clear()
                if to_delete:
                    client.delete_objects(Bucket=bucket, Delete={"Objects": to_delete})
                    s3_deleted += len(to_delete)
            except Exception:
                pass

        return {"local_deleted": local_deleted, "s3_deleted": s3_deleted}


evidence_storage = EvidenceStorage()
