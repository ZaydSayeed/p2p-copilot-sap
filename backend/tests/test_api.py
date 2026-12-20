"""HTTP API against a fresh PostgreSQL with a scripted fake LLM: queue, three-way detail,
role-based masking, policy 5.2 release authority, audit trail, copilot, KPIs."""

import pytest
from fastapi.testclient import TestClient

from app.ai.policy import index_policy
from app.api.deps import get_llm, get_session
from app.db.repository import save_dataset
from app.db.session import make_session_factory
from app.db.tables import SupplierInvoiceRow
from app.main import app
from app.matching.service import run_matching
from app.synthetic import SyntheticP2PGenerator
from tests.fakes import FakeLLM

CLERK = {"X-User": "alex.clerk", "X-Role": "ap_clerk"}
SUPERVISOR = {"X-User": "sam.supervisor", "X-Role": "ap_supervisor"}
AUDITOR = {"X-User": "ira.auditor", "X-Role": "auditor"}


@pytest.fixture(scope="module")
def client(engine):
    factory = make_session_factory(engine)
    with factory() as session:
        save_dataset(session, SyntheticP2PGenerator(seed=21).generate(n_invoices=200))
        run_matching(session)
        index_policy(session, FakeLLM())
        session.commit()

    def session_override():
        s = factory()
        try:
            yield s
            s.commit()
        finally:
            s.close()

    llm = FakeLLM()
    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[get_llm] = lambda: llm
    with TestClient(app) as c:
        c.llm = llm
        c.factory = factory
        yield c
    app.dependency_overrides.clear()


def find(client, code, max_risk=None, min_risk=None):
    items = client.get("/api/invoices?status=blocked&limit=500", headers=CLERK).json()["items"]
    for i in items:
        if i["exception_codes"] == [code]:
            risk = float(i["amount_at_risk"])
            if (max_risk is None or risk < max_risk) and (min_risk is None or risk >= min_risk):
                return i
    pytest.skip(f"no blocked invoice with only {code} in range")


def test_queue_lists_blocked_invoices_with_risk(client):
    body = client.get("/api/invoices?status=blocked", headers=CLERK).json()
    assert body["total"] > 0
    first = body["items"][0]
    assert first["status"] == "blocked" and first["payment_block"] in ("R", "A")
    assert first["exception_codes"] and first["max_severity"]


def test_detail_has_the_three_way_comparison(client):
    inv = find(client, "PRICE_VARIANCE")
    d = client.get(
        f"/api/invoices/{inv['supplier_invoice']}/{inv['fiscal_year']}", headers=CLERK
    ).json()
    line = d["lines"][0]
    assert {"invoice", "purchase_order_line", "goods_receipt"} <= set(line)
    assert d["exceptions"][0]["code"] == "PRICE_VARIANCE"
    assert any(a["action"] == "invoice.blocked" for a in d["audit"])


def test_bank_accounts_are_masked_for_clerks_only(client):
    inv = find(client, "BANK_DETAILS_CHANGED")
    url = f"/api/invoices/{inv['supplier_invoice']}/{inv['fiscal_year']}"
    clerk = client.get(url, headers=CLERK).json()
    auditor = client.get(url, headers=AUDITOR).json()
    assert clerk["header"]["bank_account_on_invoice"].startswith("****")
    assert not auditor["header"]["bank_account_on_invoice"].startswith("****")


def test_clerk_cannot_release_fraud_risk_supervisor_can(client):
    inv = find(client, "BANK_DETAILS_CHANGED")
    url = f"/api/invoices/{inv['supplier_invoice']}/{inv['fiscal_year']}/release"
    note = {"note": "Verified by call-back to the number in the master record."}
    denied = client.post(url, json=note, headers=CLERK)
    assert denied.status_code == 403 and "5.2" in denied.json()["detail"]
    ok = client.post(url, json=note, headers=SUPERVISOR)
    assert ok.status_code == 200 and ok.json()["status"] == "released"
    again = client.post(url, json=note, headers=SUPERVISOR)
    assert again.status_code == 409


def test_clerk_release_limit_is_1000(client):
    small = find(client, "PRICE_VARIANCE", max_risk=1000)
    r = client.post(
        f"/api/invoices/{small['supplier_invoice']}/{small['fiscal_year']}/release",
        json={"note": "Buyer confirmed the new price."},
        headers=CLERK,
    )
    assert r.status_code == 200


def test_auditor_cannot_change_anything_and_notes_are_required(client):
    inv = find(client, "DUPLICATE_INVOICE")
    url = f"/api/invoices/{inv['supplier_invoice']}/{inv['fiscal_year']}/reject"
    assert (
        client.post(url, json={"note": "Confirmed duplicate."}, headers=AUDITOR).status_code == 403
    )
    assert client.post(url, json={"note": ""}, headers=CLERK).status_code == 422
    assert (
        client.post(
            url, json={"note": "Confirmed duplicate of earlier invoice."}, headers=CLERK
        ).json()["status"]
        == "rejected"
    )
    with client.factory() as s:
        row = s.get(SupplierInvoiceRow, (inv["supplier_invoice"], inv["fiscal_year"]))
        assert row.payment_block is None
        assert all(e.status == "resolved" for e in row.exceptions)
    audit = client.get(
        f"/api/audit?entity_id={inv['supplier_invoice']}/{inv['fiscal_year']}", headers=AUDITOR
    ).json()
    assert audit[0]["action"] == "invoice.rejected" and audit[0]["actor"] == "alex.clerk"


def test_explain_endpoint(client):
    inv = find(client, "NO_GOODS_RECEIPT")
    client.llm.replies.append(
        {
            "summary": "No goods receipt has been posted.",
            "rationale": "Blocked per (§3.3).",
            "recommended_action": "ask_receiving_to_post_goods_receipt",
            "next_steps": ["Ask receiving to post the goods receipt in MIGO."],
            "citations": ["3.3"],
        }
    )
    r = client.post(
        f"/api/invoices/{inv['supplier_invoice']}/{inv['fiscal_year']}/explain", headers=CLERK
    ).json()
    assert r["ai_generated"] and r["recommended_action"] == "ask_receiving_to_post_goods_receipt"


def test_copilot_endpoints(client):
    declined = client.post(
        "/api/copilot/policy", json={"question": "zzzz qqqq"}, headers=CLERK
    ).json()
    assert declined["declined"]
    client.llm.replies.append(
        {"sql": "SELECT count(*) AS n FROM analytics.invoices", "explanation": "count"}
    )
    a = client.post(
        "/api/copilot/analytics", json={"question": "How many invoices?"}, headers=CLERK
    ).json()
    assert a["error"] is None and a["rows"] == [[200]]


def test_kpis_and_scorecards(client):
    k = client.get("/api/kpis", headers=CLERK).json()
    assert k["invoices"] == 200 and 0 < k["touchless_rate"] < 1
    assert k["open_exceptions"] > 0 and k["ai"]["calls"] >= 1
    cards = client.get("/api/suppliers/scorecards", headers=CLERK).json()
    assert cards and cards[0]["clean_invoice_rate"] <= cards[-1]["clean_invoice_rate"]


def test_denied_release_is_audited(client):
    inv = find(client, "DUPLICATE_INVOICE")
    key = f"{inv['supplier_invoice']}/{inv['fiscal_year']}"
    r = client.post(
        f"/api/invoices/{key}/release", json={"note": "Trying to clear the queue."}, headers=CLERK
    )
    assert r.status_code == 403
    audit = client.get(
        f"/api/audit?entity_id={key}&action=invoice.release_denied", headers=AUDITOR
    ).json()
    assert audit and audit[0]["actor"] == "alex.clerk" and "5.2" in audit[0]["payload"]["reason"]


def test_ai_oversight_is_for_auditors_and_supervisors(client):
    assert client.get("/api/governance/ai", headers=CLERK).status_code == 403
    body = client.get("/api/governance/ai", headers=AUDITOR).json()
    purposes = {row["purpose"] for row in body["by_purpose"]}
    assert {"exception_explainer", "policy_qa", "nl_analytics"} & purposes
    assert body["recent"] and "summary" in body["recent"][0]


def test_unknown_role_is_refused(client):
    assert client.get("/api/kpis", headers={"X-Role": "admin"}).status_code == 403
