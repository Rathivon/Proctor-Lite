import pytest
from datetime import timedelta
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.core.auth import hash_password, verify_password, create_access_token, decode_token

client = TestClient(app)

def test_argon2_password_hashing():
    """Verify Argon2id password hashing and verification."""
    password = "SuperSecurePassword123!"
    hashed = hash_password(password)
    assert hashed.startswith("$argon2id$")
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False

def test_jwt_token_lifecycle():
    """Verify JWT token creation, payload extraction, and expiration."""
    payload = {"sub": "user-uuid-1234", "email": "test@apex.edu", "role": "teacher"}
    token = create_access_token(payload, expires_delta=timedelta(minutes=15))
    
    decoded = decode_token(token)
    assert decoded["sub"] == "user-uuid-1234"
    assert decoded["email"] == "test@apex.edu"
    assert decoded["role"] == "teacher"
    assert "exp" in decoded

def test_auth_login_endpoints():
    """Verify /api/v1/auth/login for all user roles."""
    # 1. Owner Login
    res = client.post("/api/v1/auth/login", json={
        "email": "owner@proctorlite.com",
        "password": "OwnerMaster2026!"
    })
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["user"]["role"] == "owner"
    owner_token = data["access_token"]

    # 2. SuperAdmin Login
    res = client.post("/api/v1/auth/login", json={
        "email": "admin@apex.edu",
        "password": "ApexAdmin2026!"
    })
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "super_admin"

    # 3. Teacher Login
    res = client.post("/api/v1/auth/login", json={
        "email": "prof.sharma@apex.edu",
        "password": "ApexProf2026!"
    })
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "teacher"

    # 4. Student Login
    res = client.post("/api/v1/auth/login", json={
        "email": "alex.j@apex.edu",
        "password": "StudentPass2026!"
    })
    assert res.status_code == 200
    assert res.json()["user"]["role"] == "student"

    # 5. Invalid Password Rejection
    res_bad = client.post("/api/v1/auth/login", json={
        "email": "admin@apex.edu",
        "password": "WrongPassword123!"
    })
    assert res_bad.status_code == 401
    assert "Invalid email or password" in res_bad.json()["detail"]

    # 6. Profile /api/v1/auth/me
    res_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {owner_token}"})
    assert res_me.status_code == 200
    assert res_me.json()["email"] == "owner@proctorlite.com"

    # 7. Stateless browser refresh_token issuance & rotation
    assert "refresh_token" in data and data["refresh_token"]
    res_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]})
    assert res_ref.status_code == 200
    ref_body = res_ref.json()
    assert ref_body["access_token"]
    assert ref_body["refresh_token"]
    assert ref_body["user"]["role"] == "owner"

    # Passing access_token to /refresh must fail
    res_bad_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": owner_token})
    assert res_bad_ref.status_code == 400
