import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

client = TestClient(app)

def test_coding_sandbox_correct_solution():
    """Verify that a valid solution passes all test cases and scores 100%."""
    code = """def add(a, b):
    return a + b
"""
    test_cases = [
        {"input": "add(2, 3)", "expected": "5", "hidden": False, "points": 10.0},
        {"input": "add(-1, 1)", "expected": "0", "hidden": False, "points": 10.0},
        {"input": "add(100, 200)", "expected": "300", "hidden": True, "points": 20.0}
    ]

    # Test /run (sample tests only)
    res = client.post("/api/v1/coding/run", json={
        "code": code,
        "language": "python",
        "test_cases": test_cases
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert data["total_tests"] == 2  # Only the 2 public test cases
    assert data["passed_tests"] == 2
    assert data["percentage"] == 100.0

    # Test /evaluate (all tests including hidden)
    res_eval = client.post("/api/v1/coding/evaluate", json={
        "code": code,
        "language": "python",
        "test_cases": test_cases
    })
    assert res_eval.status_code == 200
    data_eval = res_eval.json()
    assert data_eval["status"] == "success"
    assert data_eval["total_tests"] == 3  # All 3 test cases
    assert data_eval["passed_tests"] == 3
    assert data_eval["score_earned"] == 40.0
    assert data_eval["max_score"] == 40.0
    assert data_eval["percentage"] == 100.0

def test_coding_sandbox_incorrect_solution():
    """Verify that a buggy solution reports failure on mismatched test cases."""
    code = """def multiply(a, b):
    return a + b  # Bug: returns addition instead of multiplication
"""
    test_cases = [
        {"input": "multiply(2, 3)", "expected": "6", "hidden": False, "points": 10.0},
        {"input": "multiply(0, 5)", "expected": "0", "hidden": False, "points": 10.0}
    ]

    res = client.post("/api/v1/coding/run", json={
        "code": code,
        "language": "python",
        "test_cases": test_cases
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"
    assert data["total_tests"] == 2
    assert data["passed_tests"] == 0
    assert data["results"][0]["passed"] is False
    assert data["results"][0]["actual"] == "5"

def test_coding_sandbox_security_violation_import():
    """Verify that importing forbidden modules like os, subprocess, sys is blocked by AST analysis."""
    malicious_code = """import os
def solution(x):
    os.system("echo hacked")
    return x
"""
    res = client.post("/api/v1/coding/run", json={
        "code": malicious_code,
        "language": "python",
        "test_cases": [{"input": "solution(1)", "expected": "1", "hidden": False, "points": 10.0}]
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "security_violation"
    assert data["passed_tests"] == 0
    assert "Security Violation" in data["error_message"]
    assert "os" in data["error_message"]

def test_coding_sandbox_security_violation_forbidden_call():
    """Verify that calling open(), eval(), exec() is blocked by AST analysis."""
    malicious_code = """def solution(x):
    f = open("passwords.txt", "w")
    return x
"""
    res = client.post("/api/v1/coding/run", json={
        "code": malicious_code,
        "language": "python",
        "test_cases": [{"input": "solution(1)", "expected": "1", "hidden": False, "points": 10.0}]
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "security_violation"
    assert "restricted function 'open()'" in data["error_message"]

def test_coding_sandbox_syntax_error():
    """Verify that candidate syntax error returns clean diagnostic message."""
    broken_code = """def solution(x)
    return x * 2
"""
    res = client.post("/api/v1/coding/run", json={
        "code": broken_code,
        "language": "python",
        "test_cases": [{"input": "solution(2)", "expected": "4", "hidden": False, "points": 10.0}]
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "security_violation"
    assert "Syntax Error" in data["error_message"]

def test_coding_sandbox_timeout_infinite_loop():
    """Verify that an infinite loop is killed by timeout without hanging server."""
    infinite_loop_code = """def solution(x):
    while True:
        pass
    return x
"""
    res = client.post("/api/v1/coding/run", json={
        "code": infinite_loop_code,
        "language": "python",
        "test_cases": [{"input": "solution(1)", "expected": "1", "hidden": False, "points": 10.0}]
    })
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "timeout"
    assert "Time Limit Exceeded" in data["error_message"]
