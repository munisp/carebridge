"""Run a disposable HTTP journey with local simulated counterparts only."""

import os, uuid, tempfile, sys
from unittest.mock import patch


def run(tmp):
    if (
        any(
            os.getenv(k)
            for k in (
                "OIDC_ISSUER",
                "DATABASE_URL",
                "STRIPE_KEY",
                "PARTNER_URL",
                "OPS_WEBHOOK",
                "MODEL_URL",
                "KAFKA",
                "FHIR_URL",
            )
        )
        or os.getenv("MODE", "demo") != "demo"
    ):
        raise RuntimeError("Run with a clean demo environment")
    os.environ.update(DB=tmp + "/journey.db", SIMULATE_OPERATIONS="yes")
    import main, care

    client = main.app.test_client()
    day = str(main.today())
    state = client.get("/desk").json
    member = state["members"][0]["id"]
    pid = state["providers"][0]["id"]

    def call(action, route="/desk", **fields):
        nonlocal state
        response = client.post(
            route,
            json=dict(
                action=action, fields=dict(id=member, **fields), rev=state["rev"]
            ),
            headers={"Idempotency-Key": uuid.uuid4().hex},
        )
        if response.status_code != 200:
            raise RuntimeError((action, response.status_code, response.json))
        state = response.json if route == "/desk" else client.get("/desk").json

    def cycle():
        nonlocal state
        main.sweep()
        state = client.get("/desk").json

    def data():
        return next(x for x in state["members"] if x["id"] == member)["data"]

    call(
        "lead",
        contact_reference="TEST",
        consent_reference="TEST",
        name="Journey member",
        sponsor="Family",
        plan="Gold",
        city="Lagos",
    )
    cycle()
    call("convert", lead=state["leads"][0]["id"])
    member = state["leads"][0]["member"]
    call("consent", "/api", proof="Consent reference")
    call("settle", "/api", ref="SIM-membership")
    call("share", "/api", sponsor="Family", allow="Allow", until=day)
    print("01  Lead converted, consent recorded and membership activated")
    call(
        "certify",
        provider=pid,
        references="R1,R2,R3",
        evidence="Review",
        **dict.fromkeys(care.forms["certify"]["fields"][2:-1], day)
    )
    call("screen", provider=pid, candidate_reference="TEST", consent_reference="TEST")
    cycle()
    call("clear", provider=pid, review="Independent check")
    call(
        "availability",
        provider=pid,
        service="Home check",
        visit_date=day,
        slot="Morning",
        latitude="6",
        longitude="3",
    )
    call(
        "reserve_slot",
        service="Home check",
        earliest_date=day,
        latest_date=day,
        latitude="6",
        longitude="3",
        radius_km="12",
    )
    assert data()["request"]["state"] == "Reserved"
    print("02  Screening reviewed and eligible slot reserved")
    call("link", patient="pilot1", evidence="Test linkage")
    call("allow_exchange", permission="Import and export", expires_date=day)
    call("start_sync", interval_minutes="30")
    cycle()
    assert len(data()["records"]) == 1
    call(
        "assessment",
        risks="Reviewed",
        allergies="Reviewed",
        current_medication="Reviewed",
        functional_status="Reviewed",
        emergency_plan="Reviewed",
        follow_up_date=day,
        protocol_reference="Fixture",
    )
    call("plan", **dict.fromkeys(care.areas.split(), "Reviewed"))
    call("sign_plan", signature_reference="Synthetic")
    call("review_plan", decision="Approve", review="Synthetic")
    print("03  Synthetic observation imported, assessment and plan approved")
    call("arrive", latitude="6", longitude="3", identity_reference="Check")
    call("finish", tasks="Complete", exceptions="None", evidence="TEST")
    call("confirm_visit", decision="Accept", comment="Confirmed")
    call("authorize", review="Cleared", amount_USD="50")
    visit = data()["visit_receipts"][0]["receipt"]
    print("04  Check-in, evidence, acceptance and supervisor authorization recorded")
    call("pledge", payer="sibling", country="United States", share_percent="100")
    call(
        "propose",
        purpose="Visit",
        total_USD="50",
        deposit_USD="0",
        months="0",
        agreement="TEST",
    )
    call("vote", payer="sibling", proposal=data()["proposals"][0]["id"], decision="Yes")
    bill = data()["invoices"][0]["id"]
    call("checkout", invoice=bill)
    cycle()
    call("release_transfer", invoice=bill, visit=visit, destination="acct_test")
    call("hold_transfers", reason="Verify the test account")
    cycle()
    hold = state["holds"][member]["id"]
    operation = next(x["id"] for x in state["operations"] if x["state"] == "held")
    assert len(state["journal"]) == 1
    call("lift_hold", hold=hold, review="Test account verified")
    cycle()
    assert len(state["journal"]) == 1
    call(
        "restore_transfer",
        operation=operation,
        review="Test amount and destination verified",
    )
    cycle()
    assert (
        data()["visit_receipts"][0]["settlement"].startswith("SIM-")
        and len(state["journal"]) == 2
    )
    print(
        "05  Hold blocked transfer until reapproval. Both simulated journal entries reconciled"
    )
    call("critical_visit", visit=visit, report="Simulated drill")
    cycle()
    key = state["emergencies"][0]["id"]
    call("take_call", emergency=key)
    call(
        "dispatch",
        emergency=key,
        service="Hospital",
        destination_reference="Test center",
        authorization="Exercise",
    )
    cycle()
    assert any(
        job["kind"] == "dispatch" and job["state"] == "confirmed"
        for job in state["operations"]
    )
    call("close_call", emergency=key, handoff="Simulation", outcome="Closed drill")
    case = data()["cases"][0]["id"]
    call("acknowledge", case=case, owner="Supervisor")
    call("resolve", case=case, investigation="Test", correction="Test", review="Closed")
    assert not state["emergencies"] and not state["providers"][0]["verified"]
    print(
        "06  Responder handoff and case review complete. Caregiver remains suspended."
    )
    print("PASS • Synthetic exercise only. No external requests, dispatch or funds.")
    if "--serve" in sys.argv:
        print(
            "Open http://127.0.0.1:8113/desk.html and select Journey member. Exit to erase demo."
        )
        main.app.run(host="127.0.0.1", port=8113)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, patch(
        "requests.sessions.Session.request",
        side_effect=RuntimeError("Network disabled in pilot"),
    ):
        run(tmp)
