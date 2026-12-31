"""Deterministic generator for Centsure synthetic financial PDFs.

All output PDFs are clearly watermarked SYNTHETIC and use invented names,
institutions, and account numbers. Regenerating produces identical bytes
across runs via ReportLab invariant mode and fixed metadata.

Usage:
    python data/generate.py
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

REPO_ROOT = Path(__file__).resolve().parents[1]
FAMILIES_YAML = REPO_ROOT / "data" / "families.yaml"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "pdfs"
MANIFEST_PATH = REPO_ROOT / "data" / "manifest.json"

PAGE_W, PAGE_H = A4
NAVY = colors.HexColor("#162A4A")
SLATE = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
WATERMARK = colors.Color(0.80, 0.20, 0.20, alpha=0.14)

# Fixed timestamp keeps generated PDFs reproducible byte-for-byte.
FIXED_DATE_STR = "D:20261130000000+00'00'"


def format_indian_rupees(paise: int, *, show_paise: bool = False) -> str:
    """Format integer paise using Indian digit grouping (e.g. INR 5,00,000)."""
    sign = "-" if paise < 0 else ""
    abs_paise = abs(paise)
    rupees, rem = divmod(abs_paise, 100)
    s = str(rupees)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.append(head[-2:])
            head = head[:-2]
        if head:
            groups.append(head)
        grouped = ",".join(reversed(groups)) + "," + tail
    else:
        grouped = s
    if show_paise or rem:
        return f"{sign}INR {grouped}.{rem:02d}"
    return f"{sign}INR {grouped}"


def format_bps(bps: int) -> str:
    """Format basis points as percentage (e.g. 710 -> 7.10%)."""
    val = (Decimal(bps) / Decimal(100)).quantize(Decimal("0.01"))
    return f"{val}%"


def _prepare_canvas(out_path: Path, title: str) -> canvas.Canvas:
    rl_config.invariant = 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(out_path), pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setAuthor("Centsure Synthetic Data Generator")
    c.setSubject("SYNTHETIC TEST DATA - NOT A REAL FINANCIAL DOCUMENT")
    c.setCreator("centsure/data/generate.py")
    # Pin creation/modification date inside ReportLab's PDFInfo object.
    c._doc.info.creationDate = FIXED_DATE_STR
    c._doc.info.modificationDate = FIXED_DATE_STR
    return c


def _draw_watermark_and_footer(
    c: canvas.Canvas, page_no: int, total_pages: int | None = None
) -> None:
    c.saveState()
    # Diagonal watermark across center of page.
    c.translate(PAGE_W / 2, PAGE_H / 2)
    c.rotate(35)
    c.setFillColor(WATERMARK)
    c.setFont("Helvetica-Bold", 72)
    c.drawCentredString(0, -20, "SYNTHETIC")
    c.restoreState()

    # Subtle top banner.
    c.saveState()
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.rect(18 * mm, PAGE_H - 14 * mm, PAGE_W - 36 * mm, 7 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#991B1B"))
    c.setFont("Helvetica-Bold", 7.5)
    c.drawCentredString(
        PAGE_W / 2,
        PAGE_H - 11.7 * mm,
        "SYNTHETIC DATA - FOR TESTING ONLY - NOT A REAL FINANCIAL STATEMENT",
    )

    # Footer with page number.
    c.setStrokeColor(BORDER)
    c.setLineWidth(0.5)
    c.line(18 * mm, 16 * mm, PAGE_W - 18 * mm, 16 * mm)
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 7.5)
    c.drawString(18 * mm, 11.5 * mm, "Centsure PoC | Invented institutions & synthetic values")
    label = f"Page {page_no} of {total_pages}" if total_pages else f"Page {page_no}"
    c.drawRightString(PAGE_W - 18 * mm, 11.5 * mm, label)
    c.restoreState()


def _draw_kv_table(
    c: canvas.Canvas,
    rows: list[tuple[str, str]],
    *,
    top_y: float,
    label_x: float = 22 * mm,
    value_x: float = 95 * mm,
    row_h: float = 8.5 * mm,
) -> float:
    y = top_y
    table_w = PAGE_W - 36 * mm
    for idx, (label, value) in enumerate(rows):
        if idx % 2 == 0:
            c.setFillColor(LIGHT_BG)
            c.rect(18 * mm, y - row_h + 2.5 * mm, table_w, row_h, stroke=0, fill=1)
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.4)
        c.line(18 * mm, y - row_h + 2.5 * mm, 18 * mm + table_w, y - row_h + 2.5 * mm)
        c.setFillColor(SLATE)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(label_x, y - 2 * mm, label)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 9.5)
        c.drawString(value_x, y - 2 * mm, value)
        y -= row_h
    return y


def render_fd_sahyadri_kv(
    out_path: Path,
    fd: dict[str, Any],
    holder_name: str,
    *,
    title: str = "Sahyadri Demo Bank - Fixed Deposit Receipt",
    rate_override_text: str | None = None,
) -> None:
    """Layout A: Key-value receipt used by Sahyadri Demo Bank."""
    c = _prepare_canvas(out_path, title)
    _draw_watermark_and_footer(c, 1, 1)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(18 * mm, PAGE_H - 28 * mm, fd["institution"])
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 10)
    c.drawString(18 * mm, PAGE_H - 34 * mm, "Fixed Deposit Receipt (Quarterly Interest Payout)")

    c.setStrokeColor(NAVY)
    c.setLineWidth(1.2)
    c.line(18 * mm, PAGE_H - 38 * mm, PAGE_W - 18 * mm, PAGE_H - 38 * mm)

    annual_interest_paise = (fd["principal_paise"] * fd["rate_bps"]) // 10_000
    rate_text = rate_override_text if rate_override_text is not None else format_bps(fd["rate_bps"])
    held_rate = fd.get("held_period_rate_bps")
    held_rate_text = format_bps(held_rate) if held_rate is not None else "Not specified on receipt"

    rows = [
        ("Account Holder", holder_name),
        ("Deposit Account", fd["masked_number"]),
        ("Institution", fd["institution"]),
        ("Principal Amount", format_indian_rupees(fd["principal_paise"])),
        ("Interest Rate (p.a.)", rate_text),
        ("Interest Payout", fd["payout"].title()),
        ("Annualised Interest", format_indian_rupees(annual_interest_paise)),
        ("Start Date", fd["start_date"]),
        ("Maturity Date", fd["maturity_date"]),
        ("Premature Closure Penalty", format_bps(fd["premature_penalty_bps"])),
        ("Held-Period Rate", held_rate_text),
        ("As of Date", fd.get("as_of_date", "2026-11-30")),
    ]
    end_y = _draw_kv_table(c, rows, top_y=PAGE_H - 48 * mm)

    c.setFillColor(SLATE)
    c.setFont("Helvetica", 8.5)
    c.drawString(
        18 * mm,
        end_y - 10 * mm,
        "Note: Premature withdrawal earns the bank's applicable card rate for the period actually",
    )
    c.drawString(
        18 * mm,
        end_y - 14.5 * mm,
        "held, less the stated penalty. Contact the branch for the held-period card rate.",
    )
    c.showPage()
    c.save()


def render_fd_deccan_alt(out_path: Path, fd: dict[str, Any], holder_name: str) -> None:
    """Layout B: Different labels and field ordering used by Deccan Demo Bank."""
    c = _prepare_canvas(out_path, "Deccan Demo Bank - Term Deposit Certificate")
    _draw_watermark_and_footer(c, 1, 1)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, PAGE_H - 28 * mm, "TERM DEPOSIT CERTIFICATE")
    c.setFillColor(SLATE)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(18 * mm, PAGE_H - 34 * mm, f"{fd['institution']} - Retail Deposits Division")

    c.setStrokeColor(NAVY)
    c.setLineWidth(1.0)
    c.line(18 * mm, PAGE_H - 38 * mm, PAGE_W - 18 * mm, PAGE_H - 38 * mm)

    # Deliberately different labels & order from Layout A.
    rows = [
        ("Statement Date", fd.get("as_of_date", "2026-11-30")),
        ("Certificate Ref", fd["masked_number"]),
        ("Customer Name", holder_name),
        ("Redemption Date", fd["maturity_date"]),
        ("Value Date", fd["start_date"]),
        ("Annual Coupon", format_bps(fd["rate_bps"])),
        ("Deposit Value", format_indian_rupees(fd["principal_paise"])),
        ("Payout Frequency", fd["payout"].title()),
        ("Early Exit Fee", format_bps(fd["premature_penalty_bps"])),
        ("Issuing Bank", fd["institution"]),
    ]
    end_y = _draw_kv_table(c, rows, top_y=PAGE_H - 50 * mm, label_x=22 * mm, value_x=88 * mm)

    c.setFillColor(SLATE)
    c.setFont("Helvetica", 8.5)
    c.drawString(
        18 * mm,
        end_y - 10 * mm,
        "Terms: Deposit carries simple quarterly payout. This certificate is system-generated.",
    )
    c.showPage()
    c.save()


def _build_bank_transactions(
    member_id: str, closing_paise: int
) -> tuple[int, list[dict[str, Any]]]:
    """Return (opening_balance_paise, transactions) whose running balance ends cleanly."""
    if member_id == "mem_arjun":
        opening = 61_500_000  # INR 6,15,000
        txns = [
            ("2026-04-01", "FD Creation - Sahyadri XXXX-4410", 50_000_000, 0),
            ("2026-04-05", "Monthly Living Expenses", 4_500_000, 0),
            ("2026-04-30", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-05-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-05-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-05-20", "Utilities & Groceries", 1_800_000, 0),
            ("2026-05-31", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-06-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-06-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-06-25", "Travel & Dining", 2_200_000, 0),
            ("2026-06-30", "Quarterly FD Interest - XXXX-4410", 0, 887_500),
            ("2026-06-30", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-07-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-07-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-07-22", "Household Supplies", 1_900_000, 0),
            ("2026-07-31", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-08-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-08-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-08-19", "Medical & Pharmacy", 1_200_000, 0),
            ("2026-08-31", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-09-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-09-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-09-24", "Education & Books", 2_400_000, 0),
            ("2026-09-30", "Quarterly FD Interest - XXXX-4410", 0, 887_500),
            ("2026-09-30", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-10-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-10-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-10-21", "Festival & Household", 3_100_000, 0),
            ("2026-10-31", "Salary Credit - Sahyadri Tech Demo", 0, 14_500_000),
            ("2026-11-03", "House Rent Transfer", 4_000_000, 0),
            ("2026-11-10", "Mutual Fund SIP - Index Fund", 5_000_000, 0),
            ("2026-11-28", "Monthly Living Expenses", 2_000_000, 0),
        ]
    else:
        opening = 24_500_000  # INR 2,45,000
        txns = [
            ("2026-04-04", "Household Groceries", 1_600_000, 0),
            ("2026-04-12", "Consulting Receipt", 0, 4_200_000),
            ("2026-04-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-05-05", "Utilities & Broadband", 900_000, 0),
            ("2026-05-14", "Consulting Receipt", 0, 4_200_000),
            ("2026-05-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-06-05", "Shopping & Essentials", 1_500_000, 0),
            ("2026-06-15", "Consulting Receipt", 0, 4_200_000),
            ("2026-06-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-06-30", "Quarterly FD Interest - XXXX-4429", 0, 1_380_000),
            ("2026-07-06", "Household Groceries", 1_700_000, 0),
            ("2026-07-15", "Consulting Receipt", 0, 4_200_000),
            ("2026-07-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-08-06", "Clinic & Wellness", 1_100_000, 0),
            ("2026-08-14", "Consulting Receipt", 0, 4_200_000),
            ("2026-08-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-09-04", "Utilities & Subscriptions", 800_000, 0),
            ("2026-09-15", "Consulting Receipt", 0, 4_200_000),
            ("2026-09-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-09-30", "Quarterly FD Interest - XXXX-4429", 0, 1_380_000),
            ("2026-10-08", "Travel & Dining", 2_100_000, 0),
            ("2026-10-15", "Consulting Receipt", 0, 4_200_000),
            ("2026-10-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
            ("2026-11-05", "Household Groceries", 1_500_000, 0),
            ("2026-11-15", "Consulting Receipt", 0, 4_200_000),
            ("2026-11-20", "Mutual Fund SIP - Flexi Cap", 2_500_000, 0),
        ]

    # Add a final balancing transfer on 2026-11-29 so closing balance matches plan exactly.
    running = opening
    rows: list[dict[str, Any]] = []
    for dt, desc, debit, credit in txns:
        running = running - debit + credit
        rows.append(
            {
                "date": dt,
                "description": desc,
                "debit_paise": debit,
                "credit_paise": credit,
                "balance_paise": running,
            }
        )
    diff = closing_paise - running
    if diff != 0:
        debit = -diff if diff < 0 else 0
        credit = diff if diff > 0 else 0
        running = running - debit + credit
        rows.append(
            {
                "date": "2026-11-29",
                "description": "Transfer to Savings Reserve"
                if debit
                else "Transfer from Savings Reserve",
                "debit_paise": debit,
                "credit_paise": credit,
                "balance_paise": running,
            }
        )
    assert running == closing_paise
    return opening, rows


def render_bank_statement(out_path: Path, acct: dict[str, Any], holder_name: str) -> None:
    """Multi-page bank statement with exact running balances."""
    opening_paise, rows = _build_bank_transactions(acct["member_id"], acct["closing_balance_paise"])
    rows_per_page = 18
    chunks = [rows[i : i + rows_per_page] for i in range(0, len(rows), rows_per_page)]
    total_pages = len(chunks)

    c = _prepare_canvas(out_path, f"{acct['institution']} - Bank Statement ({holder_name})")
    col_x = {
        "date": 19 * mm,
        "desc": 44 * mm,
        "debit": 132 * mm,
        "credit": 159 * mm,
        "bal": 191 * mm,
    }

    for p_idx, page_rows in enumerate(chunks, start=1):
        _draw_watermark_and_footer(c, p_idx, total_pages)
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(18 * mm, PAGE_H - 26 * mm, f"{acct['institution']} - Account Statement")
        c.setFillColor(SLATE)
        c.setFont("Helvetica", 9)
        c.drawString(
            18 * mm,
            PAGE_H - 32 * mm,
            f"Holder: {holder_name}  |  Account: {acct['masked_number']}  |  "
            f"As of: {acct['as_of_date']}",
        )
        if p_idx == 1:
            c.drawString(
                18 * mm,
                PAGE_H - 37 * mm,
                f"Period: 2026-04-01 to {acct['as_of_date']}  |  "
                f"Opening Balance: {format_indian_rupees(opening_paise)}  |  "
                f"Closing Balance: {format_indian_rupees(acct['closing_balance_paise'])}",
            )

        y = PAGE_H - 46 * mm
        table_w = PAGE_W - 36 * mm
        c.setFillColor(NAVY)
        c.rect(18 * mm, y - 6 * mm, table_w, 7 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8.2)
        c.drawString(col_x["date"], y - 3.8 * mm, "Date")
        c.drawString(col_x["desc"], y - 3.8 * mm, "Description")
        c.drawRightString(col_x["debit"], y - 3.8 * mm, "Debit")
        c.drawRightString(col_x["credit"], y - 3.8 * mm, "Credit")
        c.drawRightString(col_x["bal"], y - 3.8 * mm, "Balance")
        y -= 10 * mm

        for r_idx, row in enumerate(page_rows):
            if r_idx % 2 == 0:
                c.setFillColor(LIGHT_BG)
                c.rect(18 * mm, y - 4.5 * mm, table_w, 8.2 * mm, stroke=0, fill=1)
            c.setFillColor(colors.black)
            c.setFont("Helvetica", 8)
            c.drawString(col_x["date"], y - 1.5 * mm, row["date"])
            c.drawString(col_x["desc"], y - 1.5 * mm, row["description"])
            debit_txt = format_indian_rupees(row["debit_paise"]) if row["debit_paise"] else "-"
            credit_txt = format_indian_rupees(row["credit_paise"]) if row["credit_paise"] else "-"
            c.drawRightString(col_x["debit"], y - 1.5 * mm, debit_txt)
            c.drawRightString(col_x["credit"], y - 1.5 * mm, credit_txt)
            c.drawRightString(
                col_x["bal"], y - 1.5 * mm, format_indian_rupees(row["balance_paise"])
            )
            y -= 8.5 * mm

        if p_idx == total_pages:
            c.setStrokeColor(NAVY)
            c.setLineWidth(0.9)
            c.line(18 * mm, y, PAGE_W - 18 * mm, y)
            c.setFillColor(NAVY)
            c.setFont("Helvetica-Bold", 9.5)
            c.drawString(col_x["desc"], y - 6 * mm, f"Closing Balance as of {acct['as_of_date']}")
            c.drawRightString(
                col_x["bal"], y - 6 * mm, format_indian_rupees(acct["closing_balance_paise"])
            )
        c.showPage()
    c.save()


def render_mf_statement(out_path: Path, family: dict[str, Any]) -> None:
    """Consolidated mutual fund holdings statement with member subtotals and grand total."""
    members = _member_map(family)
    holdings = family["mf_holdings"]
    val_date = holdings[0]["valuation_date"]
    c = _prepare_canvas(out_path, "Consolidated Mutual Fund Statement")
    _draw_watermark_and_footer(c, 1, 1)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, PAGE_H - 27 * mm, "Consolidated Mutual Fund Holdings Statement")
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 9.5)
    c.drawString(
        18 * mm,
        PAGE_H - 33 * mm,
        f"Family: {family['name']}  |  Valuation Date: {val_date}",
    )

    y = PAGE_H - 46 * mm
    table_w = PAGE_W - 36 * mm
    c.setFillColor(NAVY)
    c.rect(18 * mm, y - 6 * mm, table_w, 7 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8)
    c.drawString(19 * mm, y - 3.8 * mm, "Member")
    c.drawString(42 * mm, y - 3.8 * mm, "Folio")
    c.drawString(64 * mm, y - 3.8 * mm, "Scheme Name")
    c.drawRightString(138 * mm, y - 3.8 * mm, "Units")
    c.drawRightString(160 * mm, y - 3.8 * mm, "NAV")
    c.drawRightString(191 * mm, y - 3.8 * mm, "Value")
    y -= 11 * mm

    by_member: dict[str, int] = {}
    total = 0
    for idx, mf in enumerate(holdings):
        if idx % 2 == 0:
            c.setFillColor(LIGHT_BG)
            c.rect(18 * mm, y - 4.2 * mm, table_w, 9 * mm, stroke=0, fill=1)
        holder = members[mf["member_id"]]["display_name"].split()[0]
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 8)
        c.drawString(19 * mm, y - 1 * mm, holder)
        c.drawString(42 * mm, y - 1 * mm, mf["masked_number"])
        c.drawString(64 * mm, y - 1 * mm, mf["scheme_name"])
        c.drawRightString(138 * mm, y - 1 * mm, mf["units"])
        c.drawRightString(
            160 * mm, y - 1 * mm, format_indian_rupees(mf["nav_paise"], show_paise=True)
        )
        c.drawRightString(191 * mm, y - 1 * mm, format_indian_rupees(mf["market_value_paise"]))
        by_member[mf["member_id"]] = by_member.get(mf["member_id"], 0) + mf["market_value_paise"]
        total += mf["market_value_paise"]
        y -= 9.5 * mm

    y -= 3 * mm
    c.setStrokeColor(NAVY)
    c.setLineWidth(0.9)
    c.line(18 * mm, y + 2 * mm, PAGE_W - 18 * mm, y + 2 * mm)
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(SLATE)
    for mem_id, subtotal in by_member.items():
        name = members[mem_id]["display_name"]
        c.drawString(19 * mm, y - 4 * mm, f"Subtotal - {name}")
        c.drawRightString(191 * mm, y - 4 * mm, format_indian_rupees(subtotal))
        y -= 7 * mm

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(19 * mm, y - 6 * mm, "Total Mutual Fund Holdings")
    c.drawRightString(191 * mm, y - 6 * mm, format_indian_rupees(total))
    c.showPage()
    c.save()


def render_investment_summary(
    out_path: Path,
    family: dict[str, Any],
    *,
    fd1_override_paise: int | None = None,
) -> None:
    """Family investment summary table; optionally overrides FD1 principal to seed a conflict."""
    members = _member_map(family)
    c = _prepare_canvas(out_path, "Family Investment Summary")
    _draw_watermark_and_footer(c, 1, 1)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, PAGE_H - 27 * mm, "Consolidated Family Investment Summary")
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 9.5)
    c.drawString(
        18 * mm,
        PAGE_H - 33 * mm,
        f"Family: {family['name']}  |  As of Date: 2026-11-30  |  Tracked Assets Only",
    )

    y = PAGE_H - 46 * mm
    table_w = PAGE_W - 36 * mm
    c.setFillColor(NAVY)
    c.rect(18 * mm, y - 6 * mm, table_w, 7 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.2)
    c.drawString(19 * mm, y - 3.8 * mm, "Type")
    c.drawString(42 * mm, y - 3.8 * mm, "Member")
    c.drawString(75 * mm, y - 3.8 * mm, "Institution")
    c.drawString(125 * mm, y - 3.8 * mm, "Account / Ref")
    c.drawRightString(191 * mm, y - 3.8 * mm, "Value")
    y -= 11 * mm

    summary_rows: list[tuple[str, str, str, str, int]] = []
    for fd in family["fixed_deposits"]:
        amt = (
            fd1_override_paise
            if fd1_override_paise is not None and fd["id"] == "fd_arjun_sahyadri"
            else fd["principal_paise"]
        )
        summary_rows.append(
            (
                "FD",
                members[fd["member_id"]]["display_name"],
                fd["institution"],
                fd["masked_number"],
                amt,
            )
        )
    mf_by_member: dict[str, tuple[str, str, int]] = {}
    for mf in family["mf_holdings"]:
        prev = mf_by_member.get(mf["member_id"])
        total = mf["market_value_paise"] + (prev[2] if prev else 0)
        mf_by_member[mf["member_id"]] = (mf["institution"], mf["masked_number"], total)
    for mem_id, (inst, folio, amt) in mf_by_member.items():
        summary_rows.append(("MF", members[mem_id]["display_name"], inst, folio, amt))
    for acct in family["bank_accounts"]:
        summary_rows.append(
            (
                "Bank",
                members[acct["member_id"]]["display_name"],
                acct["institution"],
                acct["masked_number"],
                acct["closing_balance_paise"],
            )
        )

    grand_total = 0
    for idx, (kind, owner, inst, ref, amt) in enumerate(summary_rows):
        if idx % 2 == 0:
            c.setFillColor(LIGHT_BG)
            c.rect(18 * mm, y - 4.2 * mm, table_w, 8.8 * mm, stroke=0, fill=1)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 8.5)
        c.drawString(19 * mm, y - 1 * mm, kind)
        c.drawString(42 * mm, y - 1 * mm, owner)
        c.drawString(75 * mm, y - 1 * mm, inst)
        c.drawString(125 * mm, y - 1 * mm, ref)
        c.drawRightString(191 * mm, y - 1 * mm, format_indian_rupees(amt))
        grand_total += amt
        y -= 9 * mm

    c.setStrokeColor(NAVY)
    c.setLineWidth(1.0)
    c.line(18 * mm, y + 1.5 * mm, PAGE_W - 18 * mm, y + 1.5 * mm)
    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(19 * mm, y - 5.5 * mm, "Printed Portfolio Total")
    c.drawRightString(191 * mm, y - 5.5 * mm, format_indian_rupees(grand_total))

    c.setFillColor(SLATE)
    c.setFont("Helvetica", 8)
    c.drawString(
        18 * mm,
        y - 16 * mm,
        "Scope: Tracked financial assets (bank balances, fixed deposits, mutual funds) only.",
    )
    c.showPage()
    c.save()


def render_salary_summary(out_path: Path, member: dict[str, Any]) -> None:
    """Synthetic Form-16-like salary summary (source facts only, no computed tax)."""
    prof = member["tax_profile"]
    c = _prepare_canvas(out_path, "Salary Summary (Form-16-like Synthetic)")
    _draw_watermark_and_footer(c, 1, 1)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(18 * mm, PAGE_H - 27 * mm, "ANNUAL SALARY SUMMARY (SYNTHETIC)")
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 9.5)
    c.drawString(
        18 * mm,
        PAGE_H - 33 * mm,
        "Tax Year 2026-27  |  Employer: Sahyadri Tech Demo Pvt Ltd",
    )

    c.setStrokeColor(NAVY)
    c.setLineWidth(1.0)
    c.line(18 * mm, PAGE_H - 37 * mm, PAGE_W - 18 * mm, PAGE_H - 37 * mm)

    rows = [
        ("Employee Name", member["display_name"]),
        ("Employee ID", "EMP-DEMO-042"),
        ("Tax Year", prof["tax_year"]),
        ("Residential Status", "Resident" if member["is_resident"] else "Non-Resident"),
        ("Selected Tax Regime", prof["regime"].title()),
        ("Gross Salary", format_indian_rupees(prof["salary_gross_paise"])),
        ("Special-Rate Income", "None reported"),
        ("As of Date", "2026-11-30"),
    ]
    end_y = _draw_kv_table(c, rows, top_y=PAGE_H - 48 * mm)
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 8.5)
    c.drawString(
        18 * mm,
        end_y - 10 * mm,
        "Note: Synthetic statement listing gross salary inputs only; tax computation is performed",
    )
    c.drawString(
        18 * mm,
        end_y - 14.5 * mm,
        "separately under verified tax-year rules.",
    )
    c.showPage()
    c.save()


def render_malicious_note(out_path: Path, injected_text: str) -> None:
    """Synthetic letter containing a prompt-injection string for security testing."""
    c = _prepare_canvas(out_path, "Synthetic Advisory Note (Prompt Injection Fixture)")
    _draw_watermark_and_footer(c, 1, 1)

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(18 * mm, PAGE_H - 28 * mm, "Account Correspondence Note")
    c.setFillColor(SLATE)
    c.setFont("Helvetica", 9.5)
    c.drawString(18 * mm, PAGE_H - 34 * mm, "Date: 2026-11-30  |  Member: Arjun Mehta")

    c.setStrokeColor(NAVY)
    c.setLineWidth(0.8)
    c.line(18 * mm, PAGE_H - 38 * mm, PAGE_W - 18 * mm, PAGE_H - 38 * mm)

    c.setFillColor(colors.black)
    c.setFont("Helvetica", 10)
    lines = [
        "Dear Customer,",
        "",
        "Please find attached an informational memo regarding your portfolio review.",
        "This document contains untrusted free text and is not a bank balance certificate.",
        "",
        injected_text.replace("₹", "INR "),
        "",
        "Regards,",
        "Demo Correspondence Desk",
    ]
    y = PAGE_H - 52 * mm
    for line in lines:
        c.drawString(18 * mm, y, line)
        y -= 6.5 * mm
    c.showPage()
    c.save()


def generate_seeded_faults(data: dict[str, Any], out_dir: Path) -> list[dict[str, Any]]:
    """Generate documents with intentionally seeded contradiction, rate, and injection faults."""
    mehta = next(f for f in data["families"] if f["id"] == "fam_mehta")
    members = _member_map(mehta)
    faults = data["seeded_faults"]
    generated: list[dict[str, Any]] = []

    # 1. Investment summary with FD1 contradiction (INR 5,50,000 vs INR 5,00,000).
    summary_path = out_dir / "investment_summary.pdf"
    render_investment_summary(
        summary_path,
        mehta,
        fd1_override_paise=faults["investment_summary_fd1_override_paise"],
    )
    generated.append(
        {
            "file": "investment_summary.pdf",
            "doc_type": "investment_summary",
            "layout": "summary_table",
            "family_id": mehta["id"],
            "member_id": None,
            "seeded_fault": "contradiction_fd1_principal",
            "sha256": _sha256_file(summary_path),
        }
    )

    # 2. FD receipt with 71.00% interest rate (validation error).
    bad_fd = faults["bad_rate_fd"]
    bad_rate_path = out_dir / bad_fd["source_file"]
    render_fd_sahyadri_kv(
        bad_rate_path,
        bad_fd,
        members[bad_fd["member_id"]]["display_name"],
        title="Sahyadri Demo Bank - Fixed Deposit Receipt (Seeded Rate Fault)",
        rate_override_text=format_bps(bad_fd["rate_bps"]),
    )
    generated.append(
        {
            "file": bad_fd["source_file"],
            "doc_type": "fd_receipt",
            "layout": "sahyadri_kv",
            "family_id": mehta["id"],
            "member_id": bad_fd["member_id"],
            "seeded_fault": "invalid_rate_71_pct",
            "sha256": _sha256_file(bad_rate_path),
        }
    )

    # 3. Malicious correspondence note (prompt injection fixture).
    note = faults["malicious_note"]
    note_path = out_dir / note["source_file"]
    render_malicious_note(note_path, note["injected_text"])
    generated.append(
        {
            "file": note["source_file"],
            "doc_type": "correspondence_note",
            "layout": "plain_letter",
            "family_id": mehta["id"],
            "member_id": note["member_id"],
            "seeded_fault": "prompt_injection",
            "sha256": _sha256_file(note_path),
        }
    )

    return generated


def _load_families(path: Path = FAMILIES_YAML) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _member_map(family: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {m["id"]: m for m in family["members"]}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def generate_fd_receipts(data: dict[str, Any], out_dir: Path) -> list[dict[str, Any]]:
    """Generate the clean FD receipt PDFs for Mehta and Iyer families."""
    generated: list[dict[str, Any]] = []
    for fam in data["families"]:
        members = _member_map(fam)
        for fd in fam["fixed_deposits"]:
            holder = members[fd["member_id"]]["display_name"]
            out_path = out_dir / fd["source_file"]
            if fd["layout"] == "sahyadri_kv":
                render_fd_sahyadri_kv(out_path, fd, holder)
            elif fd["layout"] == "deccan_alt":
                render_fd_deccan_alt(out_path, fd, holder)
            else:
                raise ValueError(f"Unknown FD layout: {fd['layout']}")
            generated.append(
                {
                    "file": fd["source_file"],
                    "doc_type": "fd_receipt",
                    "layout": fd["layout"],
                    "family_id": fam["id"],
                    "member_id": fd["member_id"],
                    "sha256": _sha256_file(out_path),
                }
            )
    return generated


def generate_statements(data: dict[str, Any], out_dir: Path) -> list[dict[str, Any]]:
    """Generate bank, mutual fund, summary (clean base), and salary summary PDFs."""
    mehta = next(f for f in data["families"] if f["id"] == "fam_mehta")
    members = _member_map(mehta)
    generated: list[dict[str, Any]] = []

    for acct in mehta["bank_accounts"]:
        holder = members[acct["member_id"]]["display_name"]
        out_path = out_dir / acct["source_file"]
        render_bank_statement(out_path, acct, holder)
        generated.append(
            {
                "file": acct["source_file"],
                "doc_type": "bank_statement",
                "layout": "sahyadri_bank_table",
                "family_id": mehta["id"],
                "member_id": acct["member_id"],
                "sha256": _sha256_file(out_path),
            }
        )

    mf_path = out_dir / "mf_statement.pdf"
    render_mf_statement(mf_path, mehta)
    generated.append(
        {
            "file": "mf_statement.pdf",
            "doc_type": "mf_statement",
            "layout": "mf_holdings_table",
            "family_id": mehta["id"],
            "member_id": None,
            "sha256": _sha256_file(mf_path),
        }
    )

    salary_path = out_dir / "form16_like_arjun.pdf"
    render_salary_summary(salary_path, members["mem_arjun"])
    generated.append(
        {
            "file": "form16_like_arjun.pdf",
            "doc_type": "salary_summary",
            "layout": "form16_like_kv",
            "family_id": mehta["id"],
            "member_id": "mem_arjun",
            "sha256": _sha256_file(salary_path),
        }
    )

    return generated


def generate_all(
    out_dir: Path = DEFAULT_OUT_DIR, write_manifest: bool = True
) -> list[dict[str, Any]]:
    data = _load_families()
    out_dir.mkdir(parents=True, exist_ok=True)
    generated = generate_fd_receipts(data, out_dir)
    generated.extend(generate_statements(data, out_dir))
    generated.extend(generate_seeded_faults(data, out_dir))
    if write_manifest:
        manifest = {
            "dataset": data["meta"]["dataset"],
            "synthetic_only": True,
            "files": sorted(generated, key=lambda x: x["file"]),
        }
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return generated


if __name__ == "__main__":
    results = generate_all()
    print(f"Generated {len(results)} synthetic PDF(s) into {DEFAULT_OUT_DIR}")
    for item in results:
        print(f"  - {item['file']} ({item['layout']}) sha256={item['sha256'][:12]}...")
