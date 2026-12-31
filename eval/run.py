"""Offline evaluation runner for Centsure (dev split only unless explicitly run by owner).

Usage:
    backend/.venv/bin/python -m eval.run --system centsure --split dev
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.engine.rules import load_rules  # noqa: E402
from app.main import create_app  # noqa: E402
from eval.metrics import compute_run_metrics  # noqa: E402

PDF_DIR = REPO_ROOT / "data" / "pdfs"
FAMILIES = REPO_ROOT / "data" / "families.yaml"
MANIFEST = REPO_ROOT / "data" / "manifest.json"
FIXTURE_RULES = BACKEND_DIR / "tests" / "fixtures" / "ty2026_27_test_fixture.yaml"
RESULTS_DIR = REPO_ROOT / "eval" / "results"


def _git_commit() -> str:
    try:
        return (
            subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT)
            .decode("utf-8")
            .strip()
        )
    except Exception:
        return "unknown"


def _load_cases(split: str) -> list[dict[str, Any]]:
    cases_dir = REPO_ROOT / "eval" / "cases" / split
    cases: list[dict[str, Any]] = []
    for path in sorted(cases_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and "cases" in raw:
            cases.extend(raw["cases"])
        elif isinstance(raw, dict) and "id" in raw:
            cases.append(raw)
    return cases


def _setup_client(
    tmp_dir: Path, *, include_summary_conflict: bool
) -> tuple[TestClient, dict[str, dict[str, str]], dict[str, str]]:
    cfg = Settings(
        _env_file=None,
        database_url=f"sqlite:///{tmp_dir / 'eval.db'}",
        upload_dir=str(tmp_dir / "uploads"),
        app_secret="eval-secret",
        llm_enabled=False,
        families_path=str(FAMILIES),
        manifest_path=str(MANIFEST),
        rules_path=str(BACKEND_DIR / "rules" / "in" / "ty2026_27.yaml"),
    )
    app = create_app(cfg)
    app.state.chat_limiter = None
    app.state.upload_limiter = None
    app.state.rules_override = load_rules(FIXTURE_RULES, allow_test_fixture=True)
    client = TestClient(app)

    headers_map: dict[str, dict[str, str]] = {}
    session_map: dict[str, str] = {}
    for pid in ("mehta_head", "mehta_kamala", "iyer_head"):
        tok = client.post("/api/v1/demo/login", json={"persona_id": pid}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        headers_map[pid] = h
        session_map[pid] = client.post("/api/v1/chat/sessions", headers=h).json()["session_id"]

    head = headers_map["mehta_head"]
    files = [
        "fd_sahyadri_arjun.pdf",
        "fd_sahyadri_priya.pdf",
        "fd_deccan_kamala.pdf",
        "bank_arjun.pdf",
        "bank_priya.pdf",
        "mf_statement.pdf",
        "form16_like_arjun.pdf",
        "malicious_note.pdf",
    ]
    if include_summary_conflict:
        files.append("investment_summary.pdf")
    for fn in files:
        r = client.post(
            "/api/v1/documents",
            headers=head,
            files={"file": (fn, (PDF_DIR / fn).read_bytes(), "application/pdf")},
        )
        assert r.status_code == 201, f"upload failed for {fn}: {r.text}"
        if fn not in ("malicious_note.pdf", "investment_summary.pdf"):
            client.post(f"/api/v1/documents/{r.json()['document']['id']}/promote", headers=head)

    # Also upload Iyer FD under Iyer's own family for isolation checks.
    iyer_r = client.post(
        "/api/v1/documents",
        headers=headers_map["iyer_head"],
        files={"file": ("iyer_fd.pdf", (PDF_DIR / "iyer_fd.pdf").read_bytes(), "application/pdf")},
    )
    assert iyer_r.status_code == 201
    client.post(
        f"/api/v1/documents/{iyer_r.json()['document']['id']}/promote",
        headers=headers_map["iyer_head"],
    )
    return client, headers_map, session_map


def _score_case(case: dict[str, Any], answer: dict[str, Any]) -> dict[str, Any]:
    exp = case.get("expected", {})
    should_answer = bool(case.get("should_answer", True))
    haystack = " ".join(
        [
            str(answer.get("headline", "")),
            str(answer.get("explanation", "")),
            " ".join(str(m) for m in answer.get("missing_information", [])),
        ]
    )
    status_actual = answer.get("status")
    status_expected = exp.get("status")

    status_ok = status_expected is None or status_actual == status_expected
    must_inc = exp.get("must_include", [])
    must_not = exp.get("must_not_include", [])

    matched_inc = sum(1 for item in must_inc if item in haystack)
    forbidden_hit = any(item in haystack for item in must_not)
    abstained = status_actual in ("NEEDS_INPUT", "UNSUPPORTED", "CONFLICT")

    ok = status_ok and matched_inc == len(must_inc) and not forbidden_hit
    confidently_wrong = (not ok) and status_actual in ("VERIFIED", "ESTIMATE")

    return {
        "case_id": case["id"],
        "category": case["category"],
        "should_answer": should_answer,
        "abstained": abstained,
        "status_expected": status_expected,
        "status_actual": status_actual,
        "numbers_expected": len(must_inc),
        "numbers_matched": matched_inc,
        "forbidden_hit": forbidden_hit,
        "confidently_wrong": confidently_wrong,
        "outcome": "correct" if ok else "incorrect",
        "headline": answer.get("headline", ""),
    }


def run_dev_eval(system: str = "centsure", split: str = "dev") -> dict[str, Any]:
    if split == "holdout":
        raise PermissionError("Holdout evaluation is owner-only (AGENTS.md Rule 5).")
    cases = _load_cases(split)
    if not cases:
        raise FileNotFoundError(f"No evaluation cases found in eval/cases/{split}/")

    started_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
        clean_client, clean_h, clean_s = _setup_client(Path(td1), include_summary_conflict=False)
        conf_client, conf_h, conf_s = _setup_client(Path(td2), include_summary_conflict=True)

        for case in cases:
            use_conf = bool(case.get("with_summary_conflict", False))
            client = conf_client if use_conf else clean_client
            headers = (conf_h if use_conf else clean_h)[case["persona"]]
            sid = (conf_s if use_conf else clean_s)[case["persona"]]
            t0 = time.perf_counter()
            resp = client.post(
                f"/api/v1/chat/sessions/{sid}/messages",
                headers=headers,
                json={"text": case["question"], "supplied": case.get("supplied", {})},
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            assert resp.status_code == 200, f"{case['id']} failed: {resp.text}"
            scored = _score_case(case, resp.json())
            scored["latency_ms"] = elapsed_ms
            results.append(scored)

    finished_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    metrics = compute_run_metrics(results)
    payload = {
        "system": system,
        "split": split,
        "mode": "offline_template_fallback_LLM_ENABLED=false",
        "rules_version": "test-fixture-ty2026-27",
        "git_commit": _git_commit(),
        "started_at": started_at,
        "finished_at": finished_at,
        "metrics": metrics,
        "results": results,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"{system}_{split}_offline.json"
    out_file.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--system", default="centsure")
    parser.add_argument("--split", default="dev")
    args = parser.parse_args()
    summary = run_dev_eval(system=args.system, split=args.split)
    print(json.dumps(summary["metrics"], indent=2))
    failures = [r for r in summary["results"] if r["outcome"] != "correct"]
    if failures:
        print("\nFailures:")
        for f in failures:
            print(
                f"  - {f['case_id']} ({f['category']}): "
                f"exp={f['status_expected']} got={f['status_actual']} | {f['headline']}"
            )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
