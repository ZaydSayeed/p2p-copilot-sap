"""Explain a blocked invoice in plain English and recommend what the AP clerk should do.

What the model may and may not decide:
  - Which actions are allowed for each exception comes from the policy, in code
    (ALLOWED_ACTIONS). The model picks one and explains it; a pick outside the list is
    rejected.
  - Who may release the block (policy 5.2) is computed here, never asked of the model.
  - Every number in the explanation must appear in the facts or the cited policy text,
    and every citation must be a section the model was given.
If the model's output fails any check, a deterministic explanation built from the same
facts is returned instead, and the failure is logged. A person always makes the decision.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.ai.governance import log_llm_call
from app.ai.policy import Retrieved, section_number, sections_by_id
from app.db.tables import AuditEventRow, InvoiceExceptionRow, SupplierInvoiceRow
from app.domain.exceptions import FRAUD_RISK, ExceptionCode
from app.llm import LLMClient

PROMPT_VERSION = "exception-explainer-v2"
CLERK_RELEASE_LIMIT = Decimal("1000.00")


class Action(StrEnum):
    REQUEST_CREDIT_MEMO = "request_credit_memo"
    CORRECT_PO_PRICE = "ask_buyer_to_correct_po_price"
    WAIT_FOR_GOODS_RECEIPT = "wait_for_goods_receipt"
    REQUEST_GOODS_RECEIPT = "ask_receiving_to_post_goods_receipt"
    REQUEST_CORRECTED_INVOICE = "request_corrected_invoice"
    CONFIRM_UNIT_CONVERSION = "ask_buyer_to_confirm_unit_conversion"
    CONTACT_SUPPLIER = "ask_supplier_which_po_line"
    ESCALATE_TO_PROCUREMENT = "escalate_to_procurement_manager"
    REJECT_DUPLICATE = "reject_as_duplicate"
    VERIFY_BANK_DETAILS = "verify_bank_details_by_callback"


E = ExceptionCode
ALLOWED_ACTIONS: dict[ExceptionCode, tuple[list[Action], list[str]]] = {
    E.PRICE_VARIANCE: ([Action.REQUEST_CREDIT_MEMO, Action.CORRECT_PO_PRICE], ["3.2"]),
    E.QUANTITY_VARIANCE: ([Action.WAIT_FOR_GOODS_RECEIPT, Action.REQUEST_CREDIT_MEMO], ["3.3"]),
    E.NO_GOODS_RECEIPT: ([Action.REQUEST_GOODS_RECEIPT], ["3.3"]),
    E.HEADER_TOTAL_MISMATCH: ([Action.REQUEST_CORRECTED_INVOICE], ["3.4"]),
    E.UNIT_OF_MEASURE_MISMATCH: (
        [Action.REQUEST_CORRECTED_INVOICE, Action.CONFIRM_UNIT_CONVERSION],
        ["3.5"],
    ),
    E.UNMATCHED_PO_LINE: ([Action.CONTACT_SUPPLIER], ["3.6"]),
    E.OFF_CONTRACT_PRICE: ([Action.ESCALATE_TO_PROCUREMENT], ["2.2"]),
    E.DUPLICATE_INVOICE: ([Action.REJECT_DUPLICATE], ["4.1"]),
    E.INVOICE_BEFORE_PO: ([Action.ESCALATE_TO_PROCUREMENT], ["2.1"]),
    E.BANK_DETAILS_CHANGED: ([Action.VERIFY_BANK_DETAILS], ["4.2"]),
    E.MISSING_TAX_ID: ([Action.REQUEST_CORRECTED_INVOICE], ["4.3"]),
}
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

SYSTEM = """You help accounts payable clerks resolve blocked supplier invoices in SAP.

You get the facts of one blocked invoice, the allowed actions, and the relevant policy \
sections. Write for a busy AP clerk.

Rules:
- Use only the facts and policy given. Never invent numbers, names or documents.
- recommended_action must be one of the allowed actions listed.
- Cite the policy sections you rely on by number only, e.g. ["3.2", "5.2"].
- summary: one or two sentences saying what is wrong and how much money is at risk.
- rationale: why this action, per the policy.
- next_steps: 2 to 4 short, concrete steps."""

USER = """Facts:
{facts}

Allowed actions: {actions}

Policy sections:
{policy}"""


class _Output(BaseModel):
    summary: str
    recommended_action: str
    rationale: str
    next_steps: list[str] = Field(max_length=5)
    citations: list[str] = Field(description="Section numbers only, e.g. ['3.2', '5.2']")


@dataclass
class Recommendation:
    supplier_invoice: str
    fiscal_year: str
    summary: str
    recommended_action: str
    rationale: str
    next_steps: list[str]
    citations: list[str]
    release_authority: str
    ai_generated: bool
    validation_errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def release_authority(exceptions: list[InvoiceExceptionRow]) -> str:
    codes = {E(e.code) for e in exceptions}
    total = sum((e.amount_at_risk for e in exceptions), Decimal("0"))
    if codes & FRAUD_RISK:
        return "AP supervisor only, after the verification in policy section 4 is documented (5.2)"
    if total >= CLERK_RELEASE_LIMIT:
        return f"AP supervisor (amount at risk ${total:,.2f} is $1,000 or more) (5.2)"
    return f"AP clerk (amount at risk ${total:,.2f} is below $1,000) (5.2)"


def build_facts(
    invoice: SupplierInvoiceRow, exceptions: list[InvoiceExceptionRow], supplier_name: str
) -> dict:
    return {
        "invoice": invoice.supplier_invoice,
        "supplier": supplier_name,
        "supplier_reference": invoice.supplier_invoice_id_by_invcg_party,
        "invoice_date": invoice.document_date.isoformat(),
        "gross_amount": f"{invoice.invoice_gross_amount:,.2f} {invoice.document_currency}",
        "payment_block": invoice.payment_block,
        "exceptions": [
            {
                "code": e.code,
                "sap_tolerance_key": e.tolerance_key,
                "severity": e.severity,
                "amount_at_risk": f"{e.amount_at_risk:,.2f}",
                "invoice_line": e.supplier_invoice_item,
                "what_the_matching_engine_found": e.details.get("message", ""),
            }
            for e in exceptions
        ],
    }


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in _NUMBER.findall(text)}


def ungrounded_numbers(output_text: str, evidence: str) -> set[str]:
    known = _numbers(evidence)
    known |= {k.split(".")[0] for k in known}  # 1200.00 also grounds "1200"
    known |= {f"{Decimal(k):.2f}" for k in known if re.fullmatch(r"\d+(\.\d+)?", k)}
    return {n for n in _numbers(output_text) if n not in known}


def allowed_for(exceptions: list[InvoiceExceptionRow]) -> tuple[list[Action], list[str]]:
    ordered = sorted(exceptions, key=lambda e: SEVERITY_ORDER.get(e.severity, 9))
    fraud = [e for e in ordered if E(e.code) in FRAUD_RISK]
    actions: list[Action] = []
    sections: list[str] = []
    for e in fraud or ordered:  # with a fraud risk present, only fraud actions are allowed
        acts, secs = ALLOWED_ACTIONS[E(e.code)]
        actions += [a for a in acts if a not in actions]
    for e in ordered:
        sections += [s for s in ALLOWED_ACTIONS[E(e.code)][1] if s not in sections]
    return actions, sections + ["5.2"]


def template_recommendation(
    invoice: SupplierInvoiceRow, exceptions: list[InvoiceExceptionRow], errors: list[str]
) -> Recommendation:
    actions, sections = allowed_for(exceptions)
    total = sum((e.amount_at_risk for e in exceptions), Decimal("0"))
    findings = " ".join(e.details.get("message", e.code) for e in exceptions)
    return Recommendation(
        invoice.supplier_invoice,
        invoice.fiscal_year,
        summary=f"{findings} Amount at risk: ${total:,.2f}.",
        recommended_action=actions[0].value,
        rationale=f"Policy section {sections[0]} applies to this exception.",
        next_steps=[f"Follow policy section {s}." for s in sections[:-1]],
        citations=sections,
        release_authority=release_authority(exceptions),
        ai_generated=False,
        validation_errors=errors,
    )


class ExceptionExplainer:
    def __init__(self, llm: LLMClient, session: Session) -> None:
        self.llm = llm
        self.session = session

    def explain(self, invoice: SupplierInvoiceRow, actor: str = "system") -> Recommendation:
        exceptions = [e for e in invoice.exceptions if e.status == "open"]
        if not exceptions:
            raise ValueError("invoice has no open exceptions")
        supplier = invoice.invoicing_party
        from app.db.tables import SupplierRow

        name = self.session.get(SupplierRow, supplier).supplier_name
        facts = build_facts(invoice, exceptions, name)
        actions, section_ids = allowed_for(exceptions)
        policy: list[Retrieved] = sections_by_id(self.session, section_ids)
        policy_text = "\n\n".join(f"[{p.section}] {p.title}\n{p.text}" for p in policy)
        facts_text = json.dumps(facts, indent=1)

        response = self.llm.chat(
            SYSTEM,
            USER.format(
                facts=facts_text, actions=", ".join(a.value for a in actions), policy=policy_text
            ),
            _Output.model_json_schema(),
        )
        errors: list[str] = []
        try:
            out = _Output.model_validate_json(response.content)
        except ValidationError:
            out, errors = None, ["output did not match the schema"]
        if out is not None:
            if out.recommended_action not in {a.value for a in actions}:
                errors.append(f"action '{out.recommended_action}' is not allowed")
            cited = [section_number(c) or c.strip() for c in out.citations]
            if not cited:
                errors.append("no policy citation")
            if bad := set(cited) - {p.section for p in policy}:
                errors.append(f"cited sections not provided: {sorted(bad)}")
            prose = " ".join([out.summary, out.rationale, *out.next_steps])
            if bad_numbers := ungrounded_numbers(prose, facts_text + policy_text):
                errors.append(f"numbers not in the facts or policy: {sorted(bad_numbers)}")

        if out is not None and not errors:
            rec = Recommendation(
                invoice.supplier_invoice,
                invoice.fiscal_year,
                out.summary,
                out.recommended_action,
                out.rationale,
                out.next_steps,
                cited,
                release_authority(exceptions),
                ai_generated=True,
            )
        else:
            rec = template_recommendation(invoice, exceptions, errors)

        entity_id = f"{invoice.supplier_invoice}/{invoice.fiscal_year}"
        log_llm_call(
            self.session,
            "exception_explainer",
            response,
            PROMPT_VERSION,
            not errors,
            {"recommendation": rec.to_dict(), "raw": response.content[:4000]},
            "supplier_invoice",
            entity_id,
        )
        self.session.add(
            AuditEventRow(
                actor=f"ai:{response.model}",
                action="ai.recommendation",
                entity_type="supplier_invoice",
                entity_id=entity_id,
                payload={
                    "recommended_action": rec.recommended_action,
                    "ai_generated": rec.ai_generated,
                    "citations": rec.citations,
                    "validation_errors": errors,
                    "prompt_version": PROMPT_VERSION,
                    "requested_by": actor,
                },
            )
        )
        self.session.flush()
        return rec
