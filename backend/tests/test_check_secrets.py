import importlib.util
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_secrets.py"
SPEC = importlib.util.spec_from_file_location("check_secrets", SCRIPT_PATH)
assert SPEC and SPEC.loader
check_secrets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_secrets)


def test_detects_groq_key_pattern_without_printing_value():
    # Construct synthetic token dynamically so the scanner does not flag this test file.
    fake = "gsk_" + ("A" * 24)
    findings = check_secrets.scan_text(f"GROQ_API_KEY={fake}\n", "sample.txt")
    assert len(findings) == 1
    assert "groq_api_key" in findings[0]
    assert fake not in findings[0]


def test_detects_private_key_header():
    header = "-----BEGIN " + "PRIVATE KEY-----"
    findings = check_secrets.scan_text(header, "key.pem")
    assert len(findings) == 1
    assert "private_key_block" in findings[0]


def test_allows_env_example_and_rejects_env(tmp_path: Path):
    env_example = tmp_path / ".env.example"
    env_example.write_text("GROQ_API_KEY=\n", encoding="utf-8")
    assert check_secrets.scan_path(env_example) == []

    real_env = tmp_path / ".env"
    real_env.write_text("GROQ_API_KEY=\n", encoding="utf-8")
    findings = check_secrets.scan_path(real_env)
    assert len(findings) == 1
    assert "forbidden environment file" in findings[0]


def test_skips_holdout_directory(tmp_path: Path):
    holdout_file = tmp_path / "eval" / "cases" / "holdout" / "secret.yaml"
    holdout_file.parent.mkdir(parents=True)
    holdout_file.write_text("gsk_" + ("B" * 24), encoding="utf-8")
    assert check_secrets.scan_path(holdout_file) == []
