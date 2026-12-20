"""AI layer, offline: policy knowledge base, RAG gates, SQL guard, read-only execution,
NL analytics repair loop, and the exception explainer's checks. A scripted fake LLM
stands in for Granite; the database tests use a fresh PostgreSQL (see conftest.py)."""

from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.ai.analytics import AnalyticsAssistant, run_readonly
from app.ai.explainer import Action, ExceptionExplainer, allowed_for, ungrounded_numbers
from app.ai.policy import index_policy, load_sections, retrieve
from app.ai.rag import DECLINE, PolicyAssistant
from app.ai.sql_guard import MAX_ROWS, UnsafeSQL, guard
from app.db.repository import save_dataset
from app.db.session import make_session_factory
from app.db.tables import AuditEventRow, LLMCallRow, SupplierInvoiceRow
from app.matching import DEFAULT_TOLERANCES
from app.matching.service import run_matching
from app.synthetic import SyntheticP2PGenerator
from tests.fakes import FakeLLM

# --------------------------------------------------------------------------- policy


def test_policy_sections_are_unique_and_complete():
    sections = load_sections()
    ids = [s.section for s in sections]
    assert len(ids) == len(set(ids)) == 24
    assert {"2.2", "3.2", "3.3", "3.4", "4.1", "4.2", "5.2"} <= set(ids)


def test_policy_numbers_match_the_matching_engine():
    """The policy the copilot cites and the tolerances the engine enforces must agree."""
    text = {s.section: s.text for s in load_sections()}
    t = DEFAULT_TOLERANCES
    assert f"{t.price_upper_pct.normalize()}%" in text["3.2"]
    assert f"${t.price_upper_abs}" in text["3.2"]
    assert f"${t.small_difference_abs}" in text["3.4"]
    assert f"{t.contract_upper_pct.normalize()}%" in text["2.2"]
    assert f"{t.duplicate_window_days} days" in text["4.1"]


# --------------------------------------------------------------------------- SQL guard


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT supplier_name, count(*) FROM exceptions GROUP BY 1",
        "select * from analytics.invoices where status = 'blocked'",
        "with t as (select * from invoices) select count(*) from t",
        "select i.supplier_name, sum(e.amount_at_risk) from invoices i "
        "join exceptions e using (supplier_invoice, fiscal_year) group by 1",
    ],
)
def test_guard_accepts_reads_on_analytics_views(sql):
    g = guard(sql)
    assert "analytics." in g.sql and g.sql.endswith(f"LIMIT {MAX_ROWS}")


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM invoices",
        "UPDATE invoices SET status = 'released'",
        "select 1 from invoices; drop table suppliers",
        "select * from public.suppliers",
        "select * from supplier_invoices",
        "select bank_account from suppliers s join public.suppliers p using (supplier)",
        "select pg_sleep(10) from invoices",
        "select * from invoices where 1 = (select count(*) from pg_catalog.pg_user)",
        "with x as (delete from invoices returning *) select * from x",
        "select * into stolen from invoices",
        "select current_setting('is_superuser') from invoices",
        "select set_config('role', 'p2p', false) from invoices",
        "COPY invoices TO '/tmp/x'",
        "select * from invoices for update",
        "GRANT ALL ON invoices TO public",
        "select 1",
        "not sql at all (",
    ],
)
def test_guard_rejects_everything_else(sql):
    with pytest.raises(UnsafeSQL):
        guard(sql)


def test_guard_lowers_an_excessive_limit_and_keeps_a_small_one():
    assert guard("select * from invoices limit 100000").sql.endswith(f"LIMIT {MAX_ROWS}")
    assert guard("select * from invoices limit 5").sql.endswith("LIMIT 5")


def test_ungrounded_numbers():
    evidence = '{"amount_at_risk": "1,240.00", "invoice": "5105600031"} limit $50.00 and 2%'
    assert (
        ungrounded_numbers("Overbilled by $1,240.00 on 5105600031, over the 2% limit.", evidence)
        == set()
    )
    assert ungrounded_numbers("Overbilled by $1,420.00.", evidence) == {"1420.00"}


# --------------------------------------------------------------------------- database-backed


@pytest.fixture(scope="module")
def db(engine):
    dataset = SyntheticP2PGenerator(seed=8).generate(n_invoices=200, n_suppliers=12)
    factory = make_session_factory(engine)
    with factory() as session:
        save_dataset(session, dataset)
        run_matching(session)
        index_policy(session, FakeLLM())
        session.commit()
    return factory


def test_policy_retrieval(db):
    with db() as session:
        top = retrieve(session, FakeLLM(), "supplier bank account details changed callback", 3)
    assert top[0].section == "4.2"


def test_rag_declines_without_calling_the_model_when_nothing_is_relevant(db):
    llm = FakeLLM()  # no scripted replies: any chat call would fail
    with db() as session:
        answer = PolicyAssistant(llm, session).ask("zzzz qqqq xxxx")
    assert answer.declined and answer.answer == DECLINE and llm.prompts == []


def test_rag_accepts_cited_answer_and_rejects_bad_citations(db):
    question = "price variance tolerance invoice line exceed unit price"
    good = {
        "answerable": True,
        "answer": "At most 2% and $50.00 per line (§3.2).",
        "citations": ["3.2"],
    }
    made_up = {"answerable": True, "answer": "Up to 10%.", "citations": ["9.9"]}
    refused = {"answerable": False, "answer": "", "citations": []}
    with db() as session:
        ok = PolicyAssistant(FakeLLM([good]), session).ask(question)
        bad = PolicyAssistant(FakeLLM([made_up]), session).ask(question)
        no = PolicyAssistant(FakeLLM([refused]), session).ask(question)
        session.commit()
        logged = session.scalar(
            select(func.count()).select_from(LLMCallRow).where(LLMCallRow.purpose == "policy_qa")
        )
    assert not ok.declined and ok.citations == ["3.2"]
    assert bad.declined and bad.reason.startswith("citations")
    assert no.declined
    assert logged == 3


def test_readonly_execution_is_enforced_by_the_database(db):
    with db() as session:
        cols, rows = run_readonly(session, "SELECT count(*) AS n FROM analytics.invoices")
        assert cols == ["n"] and rows[0][0] == 200
        for sql in (
            "SELECT count(*) FROM public.suppliers",  # base table: permission denied
            "SELECT pg_sleep(6) FROM analytics.suppliers LIMIT 1",  # statement timeout
            "DELETE FROM analytics.suppliers",  # read-only transaction
        ):
            with pytest.raises(DBAPIError):
                run_readonly(session, sql)
        # the session is back to its normal role afterwards
        assert session.scalar(select(func.count()).select_from(SupplierInvoiceRow)) == 200


def test_analytics_repairs_once_after_a_rejected_query(db):
    llm = FakeLLM(
        [
            {"sql": "SELECT * FROM public.supplier_invoices", "explanation": "first try"},
            {
                "sql": "SELECT code, count(*) AS n FROM analytics.exceptions GROUP BY code ORDER BY n DESC",
                "explanation": "exceptions by code",
            },
        ]
    )
    with db() as session:
        answer = AnalyticsAssistant(llm, session).ask("Which exception types are most common?")
    assert answer.ok and answer.attempts == 2
    assert answer.columns == ["code", "n"] and answer.rows
    assert "was rejected" in llm.prompts[1]


def test_analytics_gives_up_after_two_failures(db):
    bad = {"sql": "DROP TABLE analytics.invoices", "explanation": ""}
    with db() as session:
        answer = AnalyticsAssistant(FakeLLM([bad, bad]), session).ask("delete everything")
    assert not answer.ok and answer.rows == []


def _blocked_invoice(session, code):
    return session.scalars(
        select(SupplierInvoiceRow)
        .where(SupplierInvoiceRow.status == "blocked")
        .where(SupplierInvoiceRow.exceptions.any(code=code))
    ).first()


def test_explainer_accepts_grounded_output(db):
    with db() as session:
        inv = _blocked_invoice(session, "PRICE_VARIANCE")
        exc = next(e for e in inv.exceptions if e.code == "PRICE_VARIANCE")
        reply = {
            "summary": f"Line overbilled; ${exc.amount_at_risk:,.2f} at risk.",
            "recommended_action": Action.REQUEST_CREDIT_MEMO.value,
            "rationale": "Price variances beyond 2% or $50.00 are resolved by a credit memo (§3.2).",
            "next_steps": [
                "Email the supplier for a credit memo.",
                "Keep the block until it arrives.",
            ],
            "citations": ["3.2"],
        }
        rec = ExceptionExplainer(FakeLLM([reply]), session).explain(inv, actor="clerk@test")
        session.commit()
        audit = session.scalars(
            select(AuditEventRow).where(AuditEventRow.action == "ai.recommendation")
        ).all()
    assert rec.ai_generated and rec.recommended_action == "request_credit_memo"
    assert audit[-1].payload["requested_by"] == "clerk@test"


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"recommended_action": "release_payment"}, "not allowed"),
        ({"summary": "The supplier overbilled by $98,765.43."}, "numbers not in the facts"),
        ({"citations": ["6.2"]}, "cited sections not provided"),
        ({"citations": []}, "no policy citation"),
    ],
)
def test_explainer_falls_back_to_template_when_a_check_fails(db, change, error):
    base = {
        "summary": "Price variance.",
        "recommended_action": "request_credit_memo",
        "rationale": "Per policy.",
        "next_steps": ["Contact supplier."],
        "citations": ["3.2"],
    }
    with db() as session:
        inv = _blocked_invoice(session, "PRICE_VARIANCE")
        allowed = {
            a.value for a in allowed_for([e for e in inv.exceptions if e.status == "open"])[0]
        }
        rec = ExceptionExplainer(FakeLLM([{**base, **change}]), session).explain(inv)
        session.rollback()
    assert not rec.ai_generated
    assert any(error in e for e in rec.validation_errors)
    assert rec.recommended_action in allowed


def test_fraud_risk_limits_actions_and_release_authority(db):
    with db() as session:
        inv = _blocked_invoice(session, "BANK_DETAILS_CHANGED")
        actions, sections = allowed_for(inv.exceptions)
        rec = ExceptionExplainer(FakeLLM(["garbage"]), session).explain(inv)
        session.rollback()
    assert actions == [Action.VERIFY_BANK_DETAILS]
    assert "4.2" in sections and "5.2" in sections
    assert rec.release_authority.startswith("AP supervisor only")
    assert rec.recommended_action == "verify_bank_details_by_callback"


def test_release_authority_uses_the_1000_dollar_limit(db):
    from app.ai.explainer import release_authority

    with db() as session:
        inv = _blocked_invoice(session, "PRICE_VARIANCE")
        excs = [e for e in inv.exceptions if e.status == "open"]
        total = sum((e.amount_at_risk for e in excs), Decimal("0"))
        expected = "AP supervisor" if total >= 1000 else "AP clerk"
        assert release_authority(excs).startswith(expected)


@pytest.mark.parametrize(
    ("citation", "number"),
    [
        ("3.2", "3.2"),
        ("§3.2", "3.2"),
        ("[4.3] Supplier tax ID: Every invoice must show...", "4.3"),
        ("5.2 Release authority (MRBR)", "5.2"),
        ("3.3: The quantity invoiced may not exceed...", "3.3"),
        ("10.12", "10.12"),
        ("Section three", None),
        ("3.25", "3.25"),
        ("2247.50", None),
    ],
)
def test_section_number_accepts_the_shapes_models_cite_in(citation, number):
    from app.ai.policy import section_number

    assert section_number(citation) == number
