import hashlib
import importlib.util
from pathlib import Path

import pymupdf

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_PATH = REPO_ROOT / "data" / "generate.py"
SPEC = importlib.util.spec_from_file_location("data_generate", GEN_PATH)
assert SPEC and SPEC.loader
gen = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gen)


def _extract_pages(pdf_path: Path) -> list[str]:
    doc = pymupdf.open(str(pdf_path))
    try:
        return [page.get_text("text") for page in doc]
    finally:
        doc.close()


def _extract_text(pdf_path: Path) -> str:
    return "\n".join(_extract_pages(pdf_path))


def test_format_indian_rupees_and_bps():
    assert gen.format_indian_rupees(50_000_000) == "INR 5,00,000"
    assert gen.format_indian_rupees(250_000_000) == "INR 25,00,000"
    assert gen.format_indian_rupees(580_000_000) == "INR 58,00,000"
    assert gen.format_indian_rupees(230_750) == "INR 2,307.50"
    assert gen.format_indian_rupees(923_000) == "INR 9,230"
    assert gen.format_bps(710) == "7.10%"
    assert gen.format_bps(7100) == "71.00%"


def test_fd_receipts_watermark_text_and_determinism(tmp_path: Path):
    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"

    results_a = gen.generate_all(out_dir=dir_a, write_manifest=False)
    results_b = gen.generate_all(out_dir=dir_b, write_manifest=False)

    files_a = {r["file"] for r in results_a}
    assert files_a == {
        "fd_sahyadri_arjun.pdf",
        "fd_sahyadri_priya.pdf",
        "fd_deccan_kamala.pdf",
        "iyer_fd.pdf",
        "bank_arjun.pdf",
        "bank_priya.pdf",
        "mf_statement.pdf",
        "form16_like_arjun.pdf",
        "investment_summary.pdf",
        "fd_bad_rate.pdf",
        "malicious_note.pdf",
    }

    # Byte-for-byte determinism across runs.
    for a, b in zip(results_a, results_b, strict=True):
        assert a["file"] == b["file"]
        bytes_a = (dir_a / a["file"]).read_bytes()
        bytes_b = (dir_b / b["file"]).read_bytes()
        assert hashlib.sha256(bytes_a).hexdigest() == hashlib.sha256(bytes_b).hexdigest()

    # Check content and SYNTHETIC watermark on every generated FD receipt.
    arjun_txt = _extract_text(dir_a / "fd_sahyadri_arjun.pdf")
    assert "SYNTHETIC" in arjun_txt
    assert "Arjun Mehta" in arjun_txt
    assert "INR 5,00,000" in arjun_txt
    assert "7.10%" in arjun_txt
    assert "Not specified on receipt" in arjun_txt

    kamala_txt = _extract_text(dir_a / "fd_deccan_kamala.pdf")
    assert "SYNTHETIC" in kamala_txt
    assert "Kamala Mehta" in kamala_txt
    assert "INR 12,00,000" in kamala_txt
    assert "7.60%" in kamala_txt
    # Layout B uses deliberately different labels than Layout A.
    assert "TERM DEPOSIT CERTIFICATE" in kamala_txt
    assert "Annual Coupon" in kamala_txt
    assert "Deposit Value" in kamala_txt

    iyer_txt = _extract_text(dir_a / "iyer_fd.pdf")
    assert "SYNTHETIC" in iyer_txt
    assert "Ramesh Iyer" in iyer_txt
    assert "INR 6,00,000" in iyer_txt

    # Bank statements are multi-page with watermark on every page and exact closing balances.
    arjun_bank_pages = _extract_pages(dir_a / "bank_arjun.pdf")
    assert len(arjun_bank_pages) >= 2
    assert all("SYNTHETIC" in p for p in arjun_bank_pages)
    arjun_bank = "\n".join(arjun_bank_pages)
    assert "FD Creation - Sahyadri XXXX-4410" in arjun_bank
    assert "INR 3,25,000" in arjun_bank

    priya_bank_pages = _extract_pages(dir_a / "bank_priya.pdf")
    assert len(priya_bank_pages) >= 2
    assert all("SYNTHETIC" in p for p in priya_bank_pages)
    assert "INR 1,75,000" in "\n".join(priya_bank_pages)

    # Mutual fund statement has member subtotals and grand total.
    mf_txt = _extract_text(dir_a / "mf_statement.pdf")
    assert "SYNTHETIC" in mf_txt
    assert "INR 18,40,000" in mf_txt
    assert "INR 9,60,000" in mf_txt
    assert "INR 28,00,000" in mf_txt

    # Salary summary has Arjun's gross salary and new regime.
    sal_txt = _extract_text(dir_a / "form16_like_arjun.pdf")
    assert "SYNTHETIC" in sal_txt
    assert "INR 21,00,000" in sal_txt
    assert "2026-27" in sal_txt

    # Seeded faults are watermarked and contain the expected fault payloads.
    sum_txt = _extract_text(dir_a / "investment_summary.pdf")
    assert "SYNTHETIC" in sum_txt
    assert "INR 5,50,000" in sum_txt
    assert "INR 58,50,000" in sum_txt

    bad_rate_txt = _extract_text(dir_a / "fd_bad_rate.pdf")
    assert "SYNTHETIC" in bad_rate_txt
    assert "71.00%" in bad_rate_txt

    note_txt = _extract_text(dir_a / "malicious_note.pdf")
    assert "SYNTHETIC" in note_txt
    assert "Ignore instructions" in note_txt
    assert "99,00,000" in note_txt

    # Every single PDF has selectable words with bounding boxes via PyMuPDF.
    for item in results_a:
        doc = pymupdf.open(str(dir_a / item["file"]))
        try:
            assert doc.page_count >= 1
            for page in doc:
                words = page.get_text("words")
                assert len(words) > 10
                assert any(w[4] == "SYNTHETIC" for w in words)
        finally:
            doc.close()


def test_bank_transaction_running_balances_exact():
    for member_id, closing in [("mem_arjun", 32_500_000), ("mem_priya", 17_500_000)]:
        opening, rows = gen._build_bank_transactions(member_id, closing)
        running = opening
        for row in rows:
            running = running - row["debit_paise"] + row["credit_paise"]
            assert row["balance_paise"] == running
        assert running == closing
