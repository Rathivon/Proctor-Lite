import ast
import json
import time
import subprocess
import sys
import tempfile
import os
from typing import List, Dict, Any, Optional, Tuple
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends

from backend.app.core.tenants import resolve_tenant_context
from backend.app.core.permissions import enforce_module_enabled
from backend.app.models.tenant import Tenant

router = APIRouter(prefix="/api/v1/coding", tags=["Secure Coding Examination Engine"])

# Forbidden Python AST Nodes & Imports for Sandbox Security
FORBIDDEN_MODULES = {
    "os", "sys", "subprocess", "shutil", "socket", "urllib", "requests",
    "http", "ftplib", "smtplib", "telnetlib", "ctypes", "pickle", "shelve",
    "dbm", "sqlite3", "importlib", "posix", "pty", "commands"
}

FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "__import__", "open", "input"
}

class TestCaseSchema(BaseModel):
    input: str = Field(..., description="Function call or expression to evaluate, e.g. 'solution(5)'")
    expected: str = Field(..., description="Expected stringified return value, e.g. '120'")
    hidden: bool = Field(default=False, description="Whether test case is hidden from candidate")
    points: float = Field(default=10.0, description="Marks allocated for passing this test case")

class RunCodeRequest(BaseModel):
    code: str
    language: str = "python"
    test_cases: List[TestCaseSchema] = []
    run_hidden: bool = False

class TestCaseResult(BaseModel):
    test_number: int
    input: str
    expected: str
    actual: Optional[str] = None
    passed: bool
    is_hidden: bool
    runtime_ms: float
    error: Optional[str] = None

class CodeExecutionSummary(BaseModel):
    status: str  # "success", "error", "security_violation", "timeout"
    language: str
    total_tests: int
    passed_tests: int
    score_earned: float
    max_score: float
    percentage: float
    total_runtime_ms: float
    results: List[TestCaseResult]
    error_message: Optional[str] = None

Tuple_Validation = Tuple[bool, str]


def validate_python_code_security(source_code: str) -> Tuple_Validation:
    """
    Parses Python source code into an AST and inspects for forbidden imports,
    dangerous built-ins, and file/network access attempts.
    """
    try:
        tree = ast.parse(source_code)
    except SyntaxError as e:
        return False, f"Syntax Error on line {e.lineno}: {e.msg}"

    for node in ast.walk(tree):
        # 1. Check for `import x`
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod_base = alias.name.split('.')[0]
                if mod_base in FORBIDDEN_MODULES:
                    return False, f"Security Violation: Import of module '{alias.name}' is prohibited in the examination sandbox."
        
        # 2. Check for `from x import y`
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                mod_base = node.module.split('.')[0]
                if mod_base in FORBIDDEN_MODULES:
                    return False, f"Security Violation: Import from module '{node.module}' is prohibited in the examination sandbox."

        # 3. Check for forbidden function calls like `eval()`, `exec()`, `open()`
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                if node.func.id in FORBIDDEN_CALLS:
                    return False, f"Security Violation: Call to restricted function '{node.func.id}()' is prohibited in the examination sandbox."

    return True, ""


def execute_python_sandbox(
    candidate_code: str,
    test_cases: List[TestCaseSchema],
    run_hidden: bool = False,
    timeout_secs: float = 3.0
) -> CodeExecutionSummary:
    """
    Executes Python candidate code in an isolated subprocess against specified test cases.
    Times out strictly after `timeout_secs` to prevent infinite loops.
    """
    # 1. AST Security Analysis
    is_safe, sec_err = validate_python_code_security(candidate_code)
    if not is_safe:
        return CodeExecutionSummary(
            status="security_violation",
            language="python",
            total_tests=len(test_cases),
            passed_tests=0,
            score_earned=0.0,
            max_score=sum(tc.points for tc in test_cases),
            percentage=0.0,
            total_runtime_ms=0.0,
            results=[],
            error_message=sec_err
        )

    # Filter test cases based on run_hidden
    tests_to_run = test_cases if run_hidden else [tc for tc in test_cases if not tc.hidden]
    if not tests_to_run and test_cases:
        tests_to_run = test_cases[:1]  # Ensure at least sample runs

    # 2. Build test runner harness script
    test_cases_json = json.dumps([
        {"input": tc.input, "expected": tc.expected, "hidden": tc.hidden, "points": tc.points}
        for tc in tests_to_run
    ])

    harness = f"""# -*- coding: utf-8 -*-
import sys
import json
import time

# --- Candidate Solution ---
{candidate_code}

# --- Test Evaluation Harness ---
test_specs = json.loads({repr(test_cases_json)})
results = []

for idx, tc in enumerate(test_specs, start=1):
    expr = tc["input"]
    expected_str = tc["expected"].strip()
    is_hidden = tc["hidden"]
    points = tc["points"]

    t0 = time.perf_counter()
    passed = False
    actual_str = ""
    err_str = None

    try:
        # Evaluate candidate function expression
        val = eval(expr)
        actual_str = str(val).strip()
        passed = (actual_str == expected_str)
    except Exception as e:
        err_str = f"{{type(e).__name__}}: {{str(e)}}"
        passed = False

    t1 = time.perf_counter()
    runtime_ms = round((t1 - t0) * 1000.0, 3)

    results.append({{
        "test_number": idx,
        "input": expr if not is_hidden else "[Hidden Test Case]",
        "expected": expected_str if not is_hidden else "[Hidden Test Case]",
        "actual": actual_str if not is_hidden else ("[Output Hidden]" if passed else "[Output Mismatched]"),
        "passed": passed,
        "is_hidden": is_hidden,
        "runtime_ms": runtime_ms,
        "error": err_str
    }})

print(json.dumps(results))
"""

    # 3. Run in temporary file via subprocess
    temp_fd, temp_path = tempfile.mkstemp(suffix=".py", text=True)
    try:
        with open(temp_fd, "w", encoding="utf-8") as f:
            f.write(harness)

        t_start = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, "-I", temp_path],  # -I isolates system site-packages & environment
            capture_output=True,
            text=True,
            timeout=timeout_secs
        )
        total_runtime_ms = round((time.perf_counter() - t_start) * 1000.0, 2)

        if proc.returncode != 0:
            err_msg = proc.stderr.strip() or proc.stdout.strip() or f"Process exited with code {proc.returncode}"
            return CodeExecutionSummary(
                status="error",
                language="python",
                total_tests=len(tests_to_run),
                passed_tests=0,
                score_earned=0.0,
                max_score=sum(tc.points for tc in tests_to_run),
                percentage=0.0,
                total_runtime_ms=total_runtime_ms,
                results=[],
                error_message=f"Runtime Exception:\n{err_msg}"
            )

        output_str = proc.stdout.strip()
        raw_results = json.loads(output_str)

        test_results: List[TestCaseResult] = []
        passed_count = 0
        score_earned = 0.0
        max_score = sum(tc.points for tc in tests_to_run)

        for i, r in enumerate(raw_results):
            tc_spec = tests_to_run[i]
            res = TestCaseResult(
                test_number=r["test_number"],
                input=r["input"],
                expected=r["expected"],
                actual=r["actual"],
                passed=r["passed"],
                is_hidden=r["is_hidden"],
                runtime_ms=r["runtime_ms"],
                error=r["error"]
            )
            test_results.append(res)
            if res.passed:
                passed_count += 1
                score_earned += tc_spec.points

        percentage = round((score_earned / max_score) * 100.0, 2) if max_score > 0 else 0.0

        return CodeExecutionSummary(
            status="success",
            language="python",
            total_tests=len(tests_to_run),
            passed_tests=passed_count,
            score_earned=score_earned,
            max_score=max_score,
            percentage=percentage,
            total_runtime_ms=total_runtime_ms,
            results=test_results
        )

    except subprocess.TimeoutExpired:
        return CodeExecutionSummary(
            status="timeout",
            language="python",
            total_tests=len(tests_to_run),
            passed_tests=0,
            score_earned=0.0,
            max_score=sum(tc.points for tc in tests_to_run),
            percentage=0.0,
            total_runtime_ms=round(timeout_secs * 1000.0, 2),
            results=[],
            error_message=f"Time Limit Exceeded: Code execution exceeded maximum allowable runtime of {timeout_secs} seconds (infinite loop detected)."
        )
    except Exception as e:
        return CodeExecutionSummary(
            status="error",
            language="python",
            total_tests=len(tests_to_run),
            passed_tests=0,
            score_earned=0.0,
            max_score=sum(tc.points for tc in tests_to_run),
            percentage=0.0,
            total_runtime_ms=0.0,
            results=[],
            error_message=f"Execution Failed: {str(e)}"
        )
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass

@router.post("/run", response_model=CodeExecutionSummary)
def run_sample_code(
    req: RunCodeRequest,
    tenant: Optional[Tenant] = Depends(resolve_tenant_context),
):
    """
    Candidate endpoint: Runs candidate code against visible sample test cases.
    Hidden test cases are excluded to protect evaluation integrity.
    """
    if tenant is not None:
        enforce_module_enabled(tenant.config_json, "coding_module")
    if not req.code.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source code cannot be empty.")

    if req.language.lower() != "python":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Language '{req.language}' currently not supported in standard tier.")

    return execute_python_sandbox(
        candidate_code=req.code,
        test_cases=req.test_cases,
        run_hidden=False,
        timeout_secs=3.0
    )

@router.post("/evaluate", response_model=CodeExecutionSummary)
def evaluate_full_code_submission(
    req: RunCodeRequest,
    tenant: Optional[Tenant] = Depends(resolve_tenant_context),
):
    """
    Assessment evaluation endpoint: Runs candidate code against both visible and hidden test cases,
    returning final marks and passing percentages.
    """
    if tenant is not None:
        enforce_module_enabled(tenant.config_json, "coding_module")
    if not req.code.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Source code cannot be empty.")

    return execute_python_sandbox(
        candidate_code=req.code,
        test_cases=req.test_cases,
        run_hidden=True,
        timeout_secs=4.0
    )
