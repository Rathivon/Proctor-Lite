"""
Centralized Granular Institutional Modules & Role Capabilities Matrix.
All defaults live here so Tenant config_json merges safely across old and new tenants.
"""
from copy import deepcopy
from typing import Any, Dict
from fastapi import HTTPException, status

DEFAULT_MODULES: Dict[str, bool] = {
    "live_monitoring": True,
    "verification_queue": True,
    "department_roster": True,
    "coding_module": True,
    "screen_share_capture": True,
    "audit_reports": True,
}

DEFAULT_ADMIN_CAPABILITIES: Dict[str, bool] = {
    "exams.manage": True,
    "students.assign": True,
    "verification.review": True,
    "proctoring.remote_actions": True,
    "proctoring.override_verdict": True,
    "reports.export": True,
    "settings.manage": True,
}

# Teachers get operational proctoring & exam review capabilities by default,
# while user provisioning/overrides and institutional settings remain Admin-only unless granted.
DEFAULT_TEACHER_CAPABILITIES: Dict[str, bool] = {
    "exams.manage": True,
    "students.assign": False,
    "verification.review": True,
    "proctoring.remote_actions": True,
    "proctoring.override_verdict": False,
    "reports.export": True,
    "settings.manage": False,
}

DEFAULT_STUDENT_CAPABILITIES: Dict[str, bool] = {
    "portal.dashboard": True,
    "portal.reports": True,
    "portal.profile_edit": True,
    "portal.unassigned_entry": True,
}

DEFAULT_PROCTORING_THRESHOLDS: Dict[str, Any] = {
    "flag_threshold": 15.0,
    "tab_weight": 2.0,
    "screen_share_required": True,
    "phone_confirmation_frames": 3,
    "cooldown_seconds": 10.0,
}

CAPABILITY_TO_MODULE = {
    "verification.review": "verification_queue",
    "proctoring.remote_actions": "live_monitoring",
    "reports.export": "audit_reports",
    "students.assign": "department_roster",
}


def resolve_tenant_policy(config_json: Dict[str, Any] | None) -> Dict[str, Any]:
    """Merges stored Tenant.config_json cleanly with canonical defaults."""
    raw = deepcopy(config_json) if isinstance(config_json, dict) else {}

    legacy_flags = raw.get("feature_flags") or {}
    modules = dict(DEFAULT_MODULES)
    if isinstance(legacy_flags, dict):
        if "live_video" in legacy_flags:
            modules["live_monitoring"] = bool(legacy_flags["live_video"])
        if "coding_module" in legacy_flags:
            modules["coding_module"] = bool(legacy_flags["coding_module"])
        if "screen_share" in legacy_flags:
            modules["screen_share_capture"] = bool(legacy_flags["screen_share"])
    if isinstance(raw.get("modules"), dict):
        for k, v in raw["modules"].items():
            if k in modules:
                modules[k] = bool(v)

    raw_perms = raw.get("permissions") or {}
    admin_caps = dict(DEFAULT_ADMIN_CAPABILITIES)
    if isinstance(raw_perms.get("admin"), dict):
        for k, v in raw_perms["admin"].items():
            if k in admin_caps:
                admin_caps[k] = bool(v)

    teacher_caps = dict(DEFAULT_TEACHER_CAPABILITIES)
    if isinstance(raw_perms.get("teacher"), dict):
        for k, v in raw_perms["teacher"].items():
            if k in teacher_caps:
                teacher_caps[k] = bool(v)

    student_caps = dict(DEFAULT_STUDENT_CAPABILITIES)
    if isinstance(raw_perms.get("student"), dict):
        for k, v in raw_perms["student"].items():
            if k in student_caps:
                student_caps[k] = bool(v)

    thresholds = dict(DEFAULT_PROCTORING_THRESHOLDS)
    if isinstance(raw.get("proctoring_thresholds"), dict):
        for k, v in raw["proctoring_thresholds"].items():
            if k in thresholds and v is not None:
                thresholds[k] = v

    return {
        "modules": modules,
        "permissions": {
            "admin": admin_caps,
            "teacher": teacher_caps,
            "student": student_caps,
        },
        "proctoring_thresholds": thresholds,
    }


def enforce_module_enabled(config_json: Dict[str, Any] | None, module_key: str) -> None:
    policy = resolve_tenant_policy(config_json)
    if not policy["modules"].get(module_key, True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Module '{module_key}' is disabled for this institution by the Platform Owner.",
        )


def enforce_role_capability(
    config_json: Dict[str, Any] | None,
    role: str,
    capability: str,
) -> None:
    """Checks both parent module availability and granular capability grant."""
    policy = resolve_tenant_policy(config_json)
    linked_module = CAPABILITY_TO_MODULE.get(capability)
    if linked_module and not policy["modules"].get(linked_module, True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Institution module '{linked_module}' is disabled.",
        )

    if role == "owner":
        return

    bucket = "admin" if role == "super_admin" else ("teacher" if role == "teacher" else "student")
    caps = policy["permissions"].get(bucket, {})
    if not caps.get(capability, False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Capability '{capability}' is restricted for role '{role}' by institution policy.",
        )
