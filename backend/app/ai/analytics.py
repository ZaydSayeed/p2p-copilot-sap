"""Natural-language analytics: question -> Granite-written SQL -> guard -> read-only run.

The model sees only the analytics views. Its SQL passes the guard (sql_guard.py), then
runs in a read-only transaction as the SELECT-only role p2p_analyst with a 5 second
statement timeout. If the guard or the database rejects the query, the error goes back to
the model once for a repair; a second failure is returned as a refusal, never retried
indefinitely. The SQL is always returned with the answer so a person can check it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.ai.governance import log_llm_call
from app.ai.sql_guard import UnsafeSQL, guard
from app.llm import LLMClient

PROMPT_VERSION = "nl-sql-v2"
STATEMENT_TIMEOUT_MS = 5000

SCHEMA_DOC = """analytics.suppliers(supplier, supplier_name, country, payment_terms)
analytics.purchase_orders(purchase_order, supplier, supplier_name, company_code,
    purchase_order_date, document_currency, net_value)
analytics.invoices(supplier_invoice, fiscal_year, supplier, supplier_name,
    supplier_reference, document_date, document_currency, gross_amount, tax_amount,
    status, payment_block)
    -- status: 'received' | 'posted' | 'blocked' | 'released' | 'rejected'
    -- payment_block: 'R' (invoice verification) | 'A' (blocked for payment, fraud risk) | NULL
analytics.invoice_lines(supplier_invoice, fiscal_year, supplier_invoice_item,
    purchase_order, purchase_order_item, quantity, unit, amount)
analytics.exceptions(id, supplier_invoice, fiscal_year, supplier, supplier_name,
    document_date, code, tolerance_key, severity, amount_at_risk, status, created_at)
    -- code: PRICE_VARIANCE | QUANTITY_VARIANCE | NO_GOODS_RECEIPT | HEADER_TOTAL_MISMATCH
    --       | UNIT_OF_MEASURE_MISMATCH | UNMATCHED_PO_LINE | OFF_CONTRACT_PRICE
    --       | DUPLICATE_INVOICE | INVOICE_BEFORE_PO | BANK_DETAILS_CHANGED | MISSING_TAX_ID
    -- tolerance_key: SAP key PP | DQ | DW | BD | NULL
    -- severity: low | medium | high | critical;  status: open | resolved | dismissed
Joins: invoices/exceptions/invoice_lines on (supplier_invoice, fiscal_year);
       anything with supplier on supplier."""

SYSTEM = f"""You write one PostgreSQL SELECT query that answers an accounts payable \
analyst's question.

Available views (read-only; nothing else exists):
{SCHEMA_DOC}

Rules:
- One SELECT statement only. Never modify data.
- Use only the views and columns listed. Qualify views with the analytics schema.
- Give columns readable aliases. Round money to 2 decimals.
- Money columns (net_value, gross_amount, tax_amount, amount, amount_at_risk) are numeric \
amounts in currency units, not cents. Never divide or multiply them.
- invoices.gross_amount is already the invoice total. Join invoice_lines only when the \
question is about lines: joining it to sum header amounts counts each invoice once per line.
- When results are per supplier, show supplier_name.
- Order results meaningfully and return at most 50 rows unless asked otherwise.
- If the question cannot be answered from these views, return an empty sql and explain why."""

USER = "Question: {question}"
REPAIR = """Question: {question}

Your previous query was rejected:
{sql}
Error: {error}

Write a corrected query."""


class _Output(BaseModel):
    sql: str
    explanation: str


@dataclass
class AnalyticsAnswer:
    question: str
    sql: str | None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    explanation: str = ""
    error: str | None = None
    attempts: int = 0

    @property
    def ok(self) -> bool:
        return self.error is None


def _jsonable(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def run_readonly(session: Session, sql: str) -> tuple[list[str], list[list]]:
    """Execute guarded SQL in a nested transaction as the SELECT-only analyst role."""
    with session.begin_nested() as savepoint:
        try:
            session.execute(text("SET LOCAL ROLE p2p_analyst"))
            session.execute(text("SET LOCAL transaction_read_only = on"))
            session.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))
            session.execute(text("SET LOCAL search_path = analytics"))
            result = session.execute(text(sql))
            columns = list(result.keys())
            rows = [[_jsonable(v) for v in row] for row in result.fetchall()]
        finally:
            savepoint.rollback()  # also undoes the SET LOCALs
    session.execute(text("RESET ROLE"))
    return columns, rows


class AnalyticsAssistant:
    def __init__(self, llm: LLMClient, session: Session) -> None:
        self.llm = llm
        self.session = session

    def ask(self, question: str) -> AnalyticsAnswer:
        answer = AnalyticsAnswer(question, None)
        prompt = USER.format(question=question)
        for attempt in (1, 2):
            answer.attempts = attempt
            response = self.llm.chat(SYSTEM, prompt, _Output.model_json_schema())
            try:
                out = _Output.model_validate_json(response.content)
            except ValidationError:
                answer.error = "the model did not return a query"
                self._log(response, answer)
                continue
            answer.explanation = out.explanation
            if not out.sql.strip():
                answer.error = out.explanation or "not answerable from the analytics views"
                self._log(response, answer)
                return answer
            try:
                guarded = guard(out.sql)
                answer.sql = guarded.sql
                answer.columns, answer.rows = run_readonly(self.session, guarded.sql)
                answer.error = None
                self._log(response, answer)
                return answer
            except (UnsafeSQL, DBAPIError) as exc:
                message = str(getattr(exc, "orig", exc)).splitlines()[0]
                answer.sql, answer.error = out.sql, message
                self._log(response, answer)
                prompt = REPAIR.format(question=question, sql=out.sql, error=message)
        return answer

    def _log(self, response, answer: AnalyticsAnswer) -> None:
        log_llm_call(
            self.session,
            "nl_analytics",
            response,
            PROMPT_VERSION,
            answer.error is None,
            {
                "question": answer.question,
                "sql": answer.sql,
                "error": answer.error,
                "rows": len(answer.rows),
                "attempt": answer.attempts,
            },
        )
