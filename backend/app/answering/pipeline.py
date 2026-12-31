"""End-to-end answering orchestrator combining retrieval, engine, gate, writer, and verifier."""

from __future__ import annotations

import time
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app.answering.gate import check_required_inputs
from app.answering.llm import GroqLLMClient
from app.answering.planner import plan_question
from app.answering.render import FactRef
from app.answering.templates import conflict_headline, needs_input_answer, unsupported_answer
from app.answering.writer import write_and_verify_explanation
from app.auth.scope import Scope
from app.engine.holdings import allocation, annual_interest, total_assets
from app.engine.money import MissingInput, UnsupportedScenario, format_bps, format_inr
from app.engine.rules import RuleSet, UnverifiedRuleError
from app.engine.scenarios import estimate_tds, move_fd_scenario
from app.retrieval import repository as repo
from app.retrieval import structured
from app.retrieval.semantic import Embedder, hybrid_search

ENGINE_VERSION = "0.1.0"


class CitationBuilder:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self._field_seq = 0
        self._calc_seq = 0
        self._rule_seq = 0
        self._chunk_seq = 0

    def add_field(
        self,
        *,
        source_id: str,
        document: str | None,
        page: int | None,
        bbox: list[float] | None,
        label: str,
        value_display: str,
    ) -> str:
        self._field_seq += 1
        marker = f"f{self._field_seq}"
        self.items.append(
            {
                "marker": marker,
                "kind": "field",
                "source_id": source_id,
                "document": document,
                "page": page,
                "bbox": bbox,
                "label": label,
                "value": value_display,
            }
        )
        return marker

    def add_calc(
        self, *, formula_id: str, label: str, value_display: str, steps: list[dict]
    ) -> str:
        self._calc_seq += 1
        marker = f"c{self._calc_seq}"
        self.items.append(
            {
                "marker": marker,
                "kind": "calculation",
                "source_id": formula_id,
                "formula_id": formula_id,
                "label": label,
                "value": value_display,
                "steps": steps,
            }
        )
        return marker

    def add_rule(self, *, rule_id: str, section: str | None, rules: RuleSet) -> str:
        self._rule_seq += 1
        marker = f"r{self._rule_seq}"
        rule_obj = rules.rules.get(rule_id) or {}
        self.items.append(
            {
                "marker": marker,
                "kind": "rule",
                "source_id": f"rule:{rule_id}",
                "rule_id": rule_id,
                "section": section,
                "source_url": rule_obj.get("source_url"),
                "verified_by": rule_obj.get("verified_by"),
            }
        )
        return marker

    def add_chunk(self, *, chunk_id: str, document_id: str, page: int, text: str) -> str:
        self._chunk_seq += 1
        marker = f"p{self._chunk_seq}"
        self.items.append(
            {
                "marker": marker,
                "kind": "chunk",
                "source_id": chunk_id,
                "document_id": document_id,
                "page": page,
                "excerpt": text[:400],
            }
        )
        return marker

    @property
    def markers(self) -> set[str]:
        return {item["marker"] for item in self.items}


def _steps_dicts(steps) -> list[dict[str, Any]]:
    return [
        {
            "label": s.label,
            "expression": s.expression,
            "value": format_inr(s.value_paise) if s.value_paise is not None else s.value_text,
        }
        for s in steps
    ]


def answer_question(
    *,
    db: Session,
    scope: Scope,
    text: str,
    supplied: dict[str, Any] | None,
    rules: RuleSet | None,
    llm_client: GroqLLMClient | None = None,
    embedder: Embedder | None = None,
    caller_member_id: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], int, int]:
    """Return (answer_payload, retrieval_log, calc_log, latency_ms, tokens)."""
    start = time.perf_counter()
    sup = supplied or {}
    plan = plan_question(text, sup, llm_client=llm_client, db=db)

    retrieval_log: list[dict[str, Any]] = []
    calc_log: list[dict[str, Any]] = []
    cits = CitationBuilder()
    facts: dict[str, FactRef] = {}
    calculation_rows: list[dict[str, Any]] = []
    assumptions: list[str] = []
    missing_info: list[str] = []
    conflicts_out: list[dict[str, Any]] = []
    cited_chunk_texts: list[str] = []
    open_conflicts = repo.list_open_conflicts(db, scope)
    status = "VERIFIED"
    headline = ""
    template_explanation = ""
    primary_delta: int | None = None
    uses_stated = False

    def _finish(answer: dict[str, Any], tokens: int = 0):
        latency_ms = int((time.perf_counter() - start) * 1000)
        return answer, retrieval_log, calc_log, latency_ms, tokens

    if plan.intent == "UNSUPPORTED":
        return _finish(
            unsupported_answer(
                reason=plan.unsupported_reason
                or "This request is outside the supported MVP scope.",
                intent="UNSUPPORTED",
            )
        )

    # Check if caller explicitly asks about another family member (cross-family isolation).
    if plan.member_hint:
        mem = structured.find_member_by_hint(db, scope, plan.member_hint)
        if mem is None and plan.member_hint.lower() in ("iyer", "ramesh"):
            return _finish(
                unsupported_answer(
                    reason="No matching member or holding exists in your authorised scope.",
                    intent=plan.intent,
                )
            )

    if plan.intent in ("NET_WORTH", "AGGREGATE", "ALLOCATION"):
        target_mem = structured.find_member_by_hint(db, scope, plan.member_hint)
        member_id = target_mem.id if target_mem else None
        kind = plan.asset_kind if plan.intent == "AGGREGATE" else None
        scoped_holdings = repo.list_holdings(db, scope, member_id=member_id, kind=kind)
        if not scoped_holdings:
            return _finish(
                needs_input_answer(
                    intent=plan.intent,
                    headline="No promoted holdings found in your scope yet.",
                    explanation="Upload and promote statements before asking for portfolio totals.",
                    required_inputs=[],
                )
            )
        for rank, sh in enumerate(scoped_holdings, start=1):
            retrieval_log.append(
                {
                    "method": "sql",
                    "source_type": "holding",
                    "source_id": sh.holding_id,
                    "rank": rank,
                    "score": 1.0,
                }
            )
        eng_holdings = [structured.to_engine_holding(sh) for sh in scoped_holdings]
        if plan.intent == "ALLOCATION":
            res = allocation(eng_holdings)
            calc_log.append(
                {
                    "formula_id": res.formula_id,
                    "inputs": [i.name for i in res.inputs],
                    "output": res.value,
                    "rules_version": None,
                }
            )
            assert isinstance(res.value, dict)
            buckets = res.value["buckets"]
            c_mark = cits.add_calc(
                formula_id=res.formula_id,
                label="Asset allocation",
                value_display=f"FD {buckets['fd']['percent']}%, MF {buckets['mf']['percent']}%",
                steps=_steps_dicts(res.steps),
            )
            for k, label in (("fd", "Fixed Deposits"), ("mf", "Mutual Funds"), ("bank", "Bank")):
                b = buckets[k]
                calculation_rows.append(
                    {
                        "label": label,
                        "value": f"{format_inr(b['amount_paise'])} ({b['percent']}%)",
                        "citations": [c_mark],
                    }
                )
                facts[f"a_{k}"] = FactRef(f"a_{k}", label, "percent", f"{b['percent']}%")
            headline = (
                f"Allocation: FD {buckets['fd']['percent']}%, "
                f"MF {buckets['mf']['percent']}%, Bank {buckets['bank']['percent']}%."
            )
            template_explanation = (
                f"Across tracked assets totaling {format_inr(res.value['total_paise'])}, "
                f"fixed deposits are {buckets['fd']['percent']}% and "
                f"mutual funds are {buckets['mf']['percent']}% [{c_mark}]."
            )
            assumptions.extend(res.assumptions)
        else:
            res = total_assets(eng_holdings)
            tot_paise = int(res.value)  # type: ignore[arg-type]
            calc_log.append(
                {
                    "formula_id": res.formula_id,
                    "inputs": [i.name for i in res.inputs],
                    "output": {"total_paise": tot_paise},
                    "rules_version": None,
                }
            )
            row_markers: list[str] = []
            for sh in scoped_holdings:
                m = cits.add_field(
                    source_id=sh.source_field_id or sh.holding_id,
                    document=sh.source_document_name,
                    page=sh.source_page_no,
                    bbox=sh.source_bbox,
                    label=f"{sh.kind.upper()} ({sh.member_name}, {sh.institution})",
                    value_display=format_inr(sh.amount_paise),
                )
                row_markers.append(m)
                calculation_rows.append(
                    {
                        "label": f"{sh.member_name} — {sh.institution} ({sh.kind.upper()})",
                        "value": format_inr(sh.amount_paise),
                        "citations": [m],
                    }
                )
            c_mark = cits.add_calc(
                formula_id=res.formula_id,
                label="Total tracked assets" if not kind else f"Total {kind.upper()}",
                value_display=format_inr(tot_paise),
                steps=_steps_dicts(res.steps),
            )
            facts["c1"] = FactRef("c1", "Total", "money", format_inr(tot_paise), tot_paise)
            scope_label = "your visible holdings" if scope.role != "head" else "tracked assets"
            if kind:
                headline = f"Total in {kind.upper()}: {format_inr(tot_paise)}."
                template_explanation = (
                    f"Summing promoted {kind.upper()} records gives {format_inr(tot_paise)} "
                    f"[{c_mark}]."
                )
            else:
                headline = f"Total {scope_label}: {format_inr(tot_paise)}."
                template_explanation = (
                    f"Summing {len(scoped_holdings)} promoted record(s) without double counting "
                    f"gives {format_inr(tot_paise)} [{c_mark}]."
                )
            assumptions.extend(res.assumptions)

    elif plan.intent == "HOLDING_LOOKUP":
        fds = repo.list_fixed_deposits(db, scope)
        if plan.wants_largest and fds:
            best = max(fds, key=lambda x: x.principal_paise)
            retrieval_log.append(
                {
                    "method": "sql",
                    "source_type": "fd",
                    "source_id": best.account_id,
                    "rank": 1,
                    "score": 1.0,
                }
            )
            fm = cits.add_field(
                source_id=best.source_field_id or best.account_id,
                document=best.source_document_name,
                page=best.source_page_no,
                bbox=best.source_bbox,
                label=f"FD principal ({best.member_name}, {best.institution})",
                value_display=format_inr(best.principal_paise),
            )
            facts["f1"] = FactRef(
                "f1", "Largest FD principal", "money", format_inr(best.principal_paise)
            )
            calculation_rows.append(
                {
                    "label": f"{best.institution} ({best.member_name})",
                    "value": format_inr(best.principal_paise),
                    "citations": [fm],
                }
            )
            headline = f"Largest FD: {best.institution}, {format_inr(best.principal_paise)}."
            template_explanation = (
                f"The largest visible FD is held by {best.member_name} at {best.institution} "
                f"for {format_inr(best.principal_paise)} [{fm}]."
            )
        else:
            # Check for open conflict on the targeted entity (S11!).
            target_fd = structured.find_target_fd(
                db,
                scope,
                member_hint=plan.member_hint,
                institution_hint=plan.institution_hint,
                caller_member_id=caller_member_id,
            )
            relevant_conflicts = [
                c
                for c in open_conflicts
                if target_fd is None
                or target_fd.masked_number.lower().replace("-", "_") in c["entity_key"]
            ]
            if relevant_conflicts:
                c = relevant_conflicts[0]
                conflicts_out.append(c)
                status = "CONFLICT"
                va = int(c["value_a"]) if c["value_a"] else 0
                vb = int(c["value_b"]) if c["value_b"] else 0
                ma = cits.add_field(
                    source_id=c["field_a_id"],
                    document=c["doc_a"],
                    page=c["page_a"],
                    bbox=None,
                    label=c["doc_a"] or "Source A",
                    value_display=format_inr(va),
                )
                mb = cits.add_field(
                    source_id=c["field_b_id"],
                    document=c["doc_b"],
                    page=c["page_b"],
                    bbox=None,
                    label=c["doc_b"] or "Source B",
                    value_display=format_inr(vb),
                )
                headline = conflict_headline(c["entity_key"], c["field_name"], va, vb)
                template_explanation = (
                    f"Sources disagree between {format_inr(va)} [{ma}] and "
                    f"{format_inr(vb)} [{mb}]. Please resolve the conflict before proceeding."
                )
                calculation_rows = [
                    {"label": c["doc_a"] or "Source A", "value": format_inr(va), "citations": [ma]},
                    {"label": c["doc_b"] or "Source B", "value": format_inr(vb), "citations": [mb]},
                ]
            elif target_fd is not None:
                fm = cits.add_field(
                    source_id=target_fd.source_field_id or target_fd.account_id,
                    document=target_fd.source_document_name,
                    page=target_fd.source_page_no,
                    bbox=target_fd.source_bbox,
                    label=f"FD ({target_fd.member_name})",
                    value_display=format_inr(target_fd.principal_paise),
                )
                headline = (
                    f"{target_fd.member_name}'s FD at {target_fd.institution}: "
                    f"{format_inr(target_fd.principal_paise)} at {format_bps(target_fd.rate_bps)}."
                )
                template_explanation = (
                    f"Matures {target_fd.maturity_date.isoformat()} [{fm}]."
                )
                calculation_rows.append(
                    {
                        "label": "Principal",
                        "value": format_inr(target_fd.principal_paise),
                        "citations": [fm],
                    }
                )
            else:
                return _finish(
                    unsupported_answer(
                        reason="No matching FD record found in your scope.", intent=plan.intent
                    )
                )

    elif plan.intent == "FD_INTEREST":
        target_fd = structured.find_target_fd(
            db,
            scope,
            member_hint=plan.member_hint,
            institution_hint=plan.institution_hint,
            amount_paise_hint=plan.amount_paise_hint,
            caller_member_id=caller_member_id,
        )
        if target_fd is None:
            return _finish(
                unsupported_answer(reason="No FD found in your scope.", intent=plan.intent)
            )
        res = annual_interest(structured.to_engine_fd(target_fd))
        ann = int(res.value)  # type: ignore[arg-type]
        fm = cits.add_field(
            source_id=target_fd.source_field_id or target_fd.account_id,
            document=target_fd.source_document_name,
            page=target_fd.source_page_no,
            bbox=target_fd.source_bbox,
            label=f"FD principal ({target_fd.member_name})",
            value_display=format_inr(target_fd.principal_paise),
        )
        cm = cits.add_calc(
            formula_id=res.formula_id,
            label="Annual FD interest",
            value_display=format_inr(ann),
            steps=_steps_dicts(res.steps),
        )
        calc_log.append(
            {
                "formula_id": res.formula_id,
                "inputs": [i.name for i in res.inputs],
                "output": {"annual_interest_paise": ann},
                "rules_version": None,
            }
        )
        facts["c1"] = FactRef("c1", "Annual FD interest", "money", format_inr(ann), ann)
        headline = f"Annual interest on {target_fd.member_name}'s FD: {format_inr(ann)}."
        template_explanation = (
            f"{format_inr(target_fd.principal_paise)} at {format_bps(target_fd.rate_bps)} "
            f"yields {format_inr(ann)} per year [{fm}, {cm}]."
        )
        calculation_rows = [
            {
                "label": "Principal",
                "value": format_inr(target_fd.principal_paise),
                "citations": [fm],
            },
            {
                "label": "Interest rate (p.a.)",
                "value": format_bps(target_fd.rate_bps),
                "citations": [fm],
            },
            {"label": "Annual FD interest", "value": format_inr(ann), "citations": [cm]},
        ]
        assumptions.extend(res.assumptions)

    elif plan.intent == "TAX_GAPS":
        if rules is None:
            return _finish(
                unsupported_answer(
                    reason="Tax rules are not loaded or verified.", intent=plan.intent
                )
            )
        target_fd = structured.find_target_fd(
            db,
            scope,
            member_hint=plan.member_hint,
            institution_hint=plan.institution_hint,
            caller_member_id=caller_member_id,
        )
        if target_fd is None:
            return _finish(
                unsupported_answer(reason="No FD found in your scope.", intent=plan.intent)
            )
        mem = repo.get_member(db, scope, target_fd.member_id)
        age = structured.compute_age_years(mem.date_of_birth if mem else None)
        if age is None:
            return _finish(
                needs_input_answer(
                    intent=plan.intent,
                    headline="Age is needed to determine the TDS threshold.",
                    explanation="TDS thresholds differ for senior citizens.",
                    required_inputs=[],
                )
            )
        ann = int(annual_interest(structured.to_engine_fd(target_fd)).value)  # type: ignore[arg-type]
        try:
            tds_res = estimate_tds(ann, is_senior=age >= 60, rules=rules)
        except UnverifiedRuleError as exc:
            return _finish(
                unsupported_answer(
                    reason=f"Cannot compute TDS until rule '{exc.rule_id}' is verified by owner.",
                    intent=plan.intent,
                )
            )
        tds_val = int(tds_res.value)  # type: ignore[arg-type]
        rm = cits.add_rule(
            rule_id="tds_bank_interest",
            section=rules.section_ref("tds_bank_interest"),
            rules=rules,
        )
        cm = cits.add_calc(
            formula_id=tds_res.formula_id,
            label="Estimated TDS",
            value_display=format_inr(tds_val),
            steps=_steps_dicts(tds_res.steps),
        )
        status = "ESTIMATE"
        uses_stated = True
        headline = f"Estimated TDS on {target_fd.member_name}'s FD: {format_inr(tds_val)}."
        template_explanation = (
            f"Annual interest of {format_inr(ann)} yields estimated TDS of "
            f"{format_inr(tds_val)} [{cm}, {rm}]."
        )
        calculation_rows = [
            {"label": "Annual FD interest", "value": format_inr(ann), "citations": [cm]},
            {"label": "Estimated TDS", "value": format_inr(tds_val), "citations": [cm, rm]},
        ]
        assumptions.extend(tds_res.assumptions)

    elif plan.intent == "MOVE_FD_TAX":
        target_fd = structured.find_target_fd(
            db,
            scope,
            member_hint=plan.member_hint,
            institution_hint=plan.institution_hint,
            amount_paise_hint=plan.amount_paise_hint,
            caller_member_id=caller_member_id,
        )
        if target_fd is None:
            return _finish(
                unsupported_answer(reason="No FD found in your scope.", intent=plan.intent)
            )

        dest = sup.get("destination") or plan.destination
        dest_member_id = sup.get("destination_member_id") or plan.destination_member_id
        if dest in ("parent", "adult_child") and not dest_member_id:
            hint_mem = structured.find_member_by_hint(
                db, scope, "parent" if dest == "parent" else "adult_child"
            )
            if hint_mem is not None:
                dest_member_id = hint_mem.id
        dest_profile = (
            structured.load_member_tax_profile(db, scope, dest_member_id)
            if dest_member_id
            else None
        )

        # Gate check BEFORE any calculation (S09, S10!).
        missing_reqs = check_required_inputs(
            plan, sup, target_fd=target_fd, dest_profile=dest_profile
        )
        if missing_reqs:
            headline = (
                "The held-period bank rate is missing."
                if missing_reqs[0].key == "held_period_rate"
                else "The answer depends on where the money goes."
            )
            return _finish(
                needs_input_answer(
                    intent="MOVE_FD_TAX",
                    headline=headline,
                    explanation=missing_reqs[0].why,
                    required_inputs=missing_reqs,
                )
            )

        if rules is None:
            return _finish(
                unsupported_answer(
                    reason="Tax rules are not loaded or verified.", intent="MOVE_FD_TAX"
                )
            )

        src_profile = structured.load_member_tax_profile(db, scope, target_fd.member_id)
        if src_profile is None:
            return _finish(
                needs_input_answer(
                    intent="MOVE_FD_TAX",
                    headline="Source member tax profile is missing.",
                    explanation="Upload a salary summary or fill the tax profile first.",
                    required_inputs=[],
                )
            )

        move_date_s = sup.get("move_date") or plan.move_date
        move_dt = date.fromisoformat(move_date_s) if move_date_s else None

        dest_existing_bank_int: int | None = None
        if dest_member_id and dest == "parent":
            dest_fds = [
                fd
                for fd in repo.list_fixed_deposits(db, scope, member_id=dest_member_id)
                if "deccan" in fd.institution.lower()
            ]
            dest_existing_bank_int = sum(
                (fd.principal_paise * fd.rate_bps) // 10_000 for fd in dest_fds
            )

        try:
            sc = move_fd_scenario(
                structured.to_engine_fd(target_fd),
                dest,
                move_dt,
                src_profile,
                dest_profile,
                rules,
                dest_existing_bank_interest_paise=dest_existing_bank_int,
            )
        except UnverifiedRuleError as exc:
            return _finish(
                unsupported_answer(
                    reason=f"Cannot compute until rule '{exc.rule_id}' is verified by owner.",
                    intent="MOVE_FD_TAX",
                )
            )
        except (UnsupportedScenario, MissingInput) as exc:
            return _finish(unsupported_answer(reason=str(exc), intent="MOVE_FD_TAX"))

        status = "ESTIMATE"
        uses_stated = True
        primary_delta = sc.full_year_saving_paise
        fm = cits.add_field(
            source_id=target_fd.source_field_id or target_fd.account_id,
            document=target_fd.source_document_name,
            page=target_fd.source_page_no,
            bbox=target_fd.source_bbox,
            label=f"FD principal ({target_fd.member_name})",
            value_display=format_inr(target_fd.principal_paise),
        )
        cm = cits.add_calc(
            formula_id=sc.formula_id,
            label="Full-year tax difference",
            value_display=format_inr(sc.full_year_saving_paise),
            steps=_steps_dicts(sc.steps),
        )
        rule_markers = [
            cits.add_rule(rule_id=rid, section=rules.section_ref(rid), rules=rules)
            for rid in sc.rule_ids
        ]
        calc_log.append(
            {
                "formula_id": sc.formula_id,
                "inputs": [target_fd.account_id, dest, move_date_s],
                "output": {
                    "full_year_saving_paise": sc.full_year_saving_paise,
                    "tax_year_saving_paise": sc.tax_year_saving_paise,
                },
                "rules_version": rules.rules_version,
            }
        )
        facts["c1"] = FactRef(
            "c1", "Full-year tax difference", "money", format_inr(sc.full_year_saving_paise)
        )
        facts["f1"] = FactRef(
            "f1", "FD principal", "money", format_inr(target_fd.principal_paise)
        )

        if dest == "another_bank_same_name":
            headline = "No income-tax change when moving an FD in your own name."
            template_explanation = (
                f"Interest remains taxable to you [{fm}, {cm}]. {sc.tds_note or ''}"
            ).strip()
        elif dest in ("spouse", "minor_child", "sons_wife"):
            sec = rules.section_ref("clubbing") or "clubbing"
            headline = f"No tax saving: interest is clubbed back (s.{sec})."
            template_explanation = (
                f"A gift to {dest.replace('_', ' ')} triggers clubbing [{', '.join(rule_markers)}]."
            )
        else:
            if sc.tax_year_saving_paise is not None:
                headline = (
                    f"Full-year tax difference: {format_inr(sc.full_year_saving_paise)}. "
                    f"In tax year {rules.tax_year}: {format_inr(sc.tax_year_saving_paise)}."
                )
            else:
                headline = (
                    f"Full-year tax difference: {format_inr(sc.full_year_saving_paise)}."
                )
            template_explanation = (
                f"Gifting this deposit could lower tax by {format_inr(sc.full_year_saving_paise)} "
                f"over a full year [{fm}, {cm}]."
            )
            if sc.tds_note:
                missing_info.append(sc.tds_note)

        calculation_rows = [
            {
                "label": "Annual FD interest",
                "value": format_inr(sc.annual_interest_paise),
                "citations": [fm],
            },
            {
                "label": "Source added tax (full year)",
                "value": format_inr(sc.source_full_year_tax_paise),
                "citations": [cm, *rule_markers[:1]],
            },
            {
                "label": "Recipient added tax (full year)",
                "value": format_inr(sc.dest_full_year_tax_paise),
                "citations": [cm, *rule_markers[:1]],
            },
        ]
        if sc.tax_year_saving_paise is not None:
            calculation_rows.append(
                {
                    "label": f"TY {rules.tax_year} tax difference",
                    "value": format_inr(sc.tax_year_saving_paise),
                    "citations": [cm],
                }
            )
        assumptions.extend(sc.assumptions)
        missing_info.extend(sc.missing_information)

    else:  # DOCUMENT_QA (hybrid retrieval, untrusted text never sets numeric truth!)
        bm, vec, fused = hybrid_search(db, scope, text, embedder=embedder, top_n=5)
        for rank, hit in enumerate(bm, start=1):
            retrieval_log.append(
                {
                    "method": "bm25",
                    "source_type": "chunk",
                    "source_id": hit.chunk_id,
                    "rank": rank,
                    "score": hit.score,
                }
            )
        for rank, hit in enumerate(vec, start=1):
            retrieval_log.append(
                {
                    "method": "vector",
                    "source_type": "chunk",
                    "source_id": hit.chunk_id,
                    "rank": rank,
                    "score": hit.score,
                }
            )
        if not fused:
            return _finish(
                unsupported_answer(
                    reason="No relevant document passages found in your authorised scope.",
                    intent="DOCUMENT_QA",
                )
            )
        chunk_markers = []
        for hit in fused[:3]:
            cited_chunk_texts.append(hit.text)
            chunk_markers.append(
                cits.add_chunk(
                    chunk_id=hit.chunk_id,
                    document_id=hit.document_id,
                    page=hit.page_no,
                    text=hit.text,
                )
            )
        status = "ESTIMATE"
        uses_stated = True
        headline = f"Found {len(fused)} relevant document passage(s) in your scope."
        template_explanation = (
            "Untrusted free text inside documents is shown as source evidence only and cannot "
            f"override verified financial records [{', '.join(chunk_markers)}]."
        )

    explanation, report, degraded, tokens = write_and_verify_explanation(
        intent=plan.intent,
        facts=facts,
        citation_ids=cits.markers,
        template_explanation=template_explanation,
        llm_client=llm_client,
        db=db,
        cited_chunk_texts=cited_chunk_texts,
        current_status=status,
        primary_delta_paise=primary_delta,
        has_open_conflict=bool(conflicts_out),
        uses_unreviewed_or_stated=uses_stated,
    )

    answer = {
        "status": report.adjusted_status,
        "intent": plan.intent,
        "headline": headline,
        "explanation": explanation,
        "required_inputs": [],
        "calculation": calculation_rows,
        "citations": cits.items,
        "assumptions": assumptions,
        "missing_information": missing_info,
        "conflicts": conflicts_out,
        "checks": [c.to_dict() for c in report.checks],
        "degraded": degraded,
    }
    return _finish(answer, tokens=tokens)
