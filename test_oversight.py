"""HTTP workflow tests on independent staff and external identities."""

import uuid, os, time, json
from unittest import TestCase
from unittest.mock import patch
from flask import g
from test_app import main
import logistics, simulation, care
import test_automation


class Review(TestCase):
    def setUp(self):
        self.fixture = test_automation.Automation()
        self.fixture.setUp()
        self.t = self.fixture.t
        self.m = self.fixture.mid
        self.client = main.app.test_client()

    def tearDown(self):
        with main.db() as q:
            for name in ("decisions", "exception_reviews", "payout_holds", "handoffs"):
                q("DELETE FROM " + name + " WHERE tenant=?", (self.t,))
        self.fixture.tearDown()

    def request(
        self, actor, role, action=None, expected=200, key=None, tenant=None, **p
    ):
        def identity():
            g.assignment = self.m
            return (
                tenant or self.t,
                actor,
                [role] if role in ("beneficiary", "sponsor") else ["admin", role],
            )

        with patch.object(main, "identity", identity), patch.object(
            main, "issuer", "fixture"
        ), patch.dict(os.environ, MODE="deployed"):
            res = self.client.get("/desk")
            self.assertEqual(res.status_code, 200, res.data)
            if action:
                res = self.client.post(
                    "/desk",
                    json={
                        "rev": res.json["rev"],
                        "action": action,
                        "fields": dict(id=self.m, **p),
                    },
                    headers={"Idempotency-Key": key or uuid.uuid4().hex},
                )
            self.assertEqual(res.status_code, expected, res.data)
            return res.json

    def emergency(self):
        return self.request(
            "intake", "admin", "incident", severity="Critical", report="Simulated"
        )["emergencies"][0]["id"]

    def test_response_handoff(self):
        k = self.emergency()
        self.request("a", "admin", "take_call", 403, emergency=k)
        self.request("a", "responder", "take_call", emergency=k)
        state = self.request(
            "a",
            "responder",
            "offer_handoff",
            emergency=k,
            recipient="b",
            reason="Shift change",
        )
        self.assertEqual(state["emergencies"][0]["owner"], "a")
        self.request("c", "responder", "accept_handoff", 422, emergency=k)
        self.request(
            "a",
            "responder",
            "close_call",
            422,
            emergency=k,
            handoff="test",
            outcome="test",
        )
        x = self.request("b", "responder", "accept_handoff", emergency=k)
        self.assertEqual(x["emergencies"][0]["owner"], "b")
        self.request(
            "a",
            "responder",
            "close_call",
            422,
            emergency=k,
            handoff="test",
            outcome="test",
        )
        x = self.request(
            "b", "responder", "close_call", emergency=k, handoff="test", outcome="test"
        )
        self.assertEqual(x["emergencies"], [])
        self.assertEqual(x["decisions"][1]["actor"], "b")

    def test_offline_fallback(self):
        k = self.emergency()
        self.request("a", "responder", "take_call", emergency=k)
        self.request(
            "a",
            "responder",
            "dispatch",
            emergency=k,
            service="Hospital",
            destination_reference="test",
            authorization="test",
        )
        self.request(
            "a",
            "responder",
            "close_call",
            422,
            emergency=k,
            handoff="test",
            outcome="test",
        )
        self.request(
            "a",
            "responder",
            "fallback_close",
            422,
            emergency=k,
            handoff="test",
            outcome="test",
            offline_reference="",
        )
        state = self.request(
            "a",
            "responder",
            "fallback_close",
            emergency=k,
            handoff="test",
            outcome="test",
            offline_reference="Signed drill",
        )
        self.assertEqual(state["emergencies"], [])
        self.assertEqual(
            next(x["state"] for x in state["operations"] if x["kind"] == "dispatch"),
            "cancelled",
        )
        with main.db() as q:
            self.assertEqual(
                json.loads(
                    q("SELECT report FROM responses WHERE id=?", (k,)).fetchone()[0]
                )["offline_reference"],
                "Signed drill",
            )

    def test_independent_safeguarding(self):
        k = self.emergency()
        x = self.request("caseworker", "safeguarding_reviewer")
        case = next(
            y["fields"]["case"]
            for y in x["review_queue"]
            if y["action"] == "acknowledge"
        )
        self.request(
            "caseworker",
            "safeguarding_reviewer",
            "acknowledge",
            case=case,
            owner="Supervisor",
        )
        fields = dict(
            case=case, investigation="Review", correction="Correction", review="Signed"
        )
        self.request("second", "safeguarding_reviewer", "resolve", 422, **fields)
        self.request("a", "responder", "take_call", emergency=k)
        self.request(
            "a",
            "responder",
            "close_call",
            emergency=k,
            handoff="case",
            outcome="signed",
        )
        for reviewer in ("intake", "caseworker"):
            self.request(reviewer, "safeguarding_reviewer", "resolve", 422, **fields)
        x = self.request("second", "safeguarding_reviewer", "resolve", **fields)
        self.assertFalse(x["review_queue"])

    def test_hold_and_transfer(self):
        f = self.fixture
        receipt = f.visit()
        f.do("pledge", payer="sponsor", country="US", share_percent="100")
        c = f.do(
            "propose",
            purpose="care",
            total_USD="50",
            deposit_USD="0",
            months="0",
            agreement="signed",
        )
        c = f.do(
            "vote", payer="sponsor", proposal=c["proposals"][0]["id"], decision="Yes"
        )
        bill = c["invoices"][0]["id"]
        f.do("checkout", invoice=bill)
        f.work()
        f.do("release_transfer", invoice=bill, visit=receipt, destination="acct_demo")
        x = self.request("lead", "admin", "hold_transfers", reason="Recheck evidence")
        hold = x["holds"][self.m]["id"]
        op = next(x["id"] for x in x["operations"] if x["kind"] == "transfer")

        def no_send(*args):
            self.fail("Must not send")

        f.work(no_send)
        self.request(
            "lead", "finance_reviewer", "lift_hold", 422, hold=hold, review="Self"
        )
        self.request(
            "b",
            "finance_reviewer",
            "restore_transfer",
            422,
            operation=op,
            review="Early",
        )
        self.request("b", "finance_reviewer", "lift_hold", hold=hold, review="Verified")
        f.work(no_send)
        self.request(
            "operator",
            "finance_reviewer",
            "restore_transfer",
            422,
            operation=op,
            review="Self",
        )
        self.request(
            "c", "finance_reviewer", "restore_transfer", operation=op, review="Verified"
        )
        f.work()
        with main.db() as q:
            self.assertEqual(len(logistics.finance(q, self.t)), 2)

    def test_visibility_and_duplicate(self):
        for role in ("beneficiary", "sponsor"):
            self.request("test", role, "hold_transfers", 403, reason="X")
            x = self.request("test", role)
            for field in ("decisions", "review_queue", "holds"):
                self.assertNotIn(field, x)
        x = self.request("owner", "admin", "hold_transfers", reason="test", key="a")
        y = self.request("owner", "admin", "hold_transfers", reason="test", key="a")
        self.assertEqual(x["rev"], y["rev"])
        self.assertEqual(len(y["decisions"]), 1)
        with main.db() as q:
            self.assertFalse(
                q(
                    "SELECT 1 FROM decisions WHERE tenant=? AND subject=?",
                    ("other", self.m),
                ).fetchone()
            )

    def test_review_without_resending(self):
        with main.db() as q:
            key = logistics.enqueue(
                q, self.t, self.m, "remind", "test", dict(template="renew")
            )
            q("UPDATE operations SET state='review' WHERE id=?", (key,))
        args = dict(
            operation=key, finding="Partner unavailable", evidence="support ticket"
        )
        self.request("a", "admin", "review_exception", 403, **args)
        x = self.request("a", "operations_reviewer", "review_exception", **args)
        self.assertEqual(x["operations"][0]["state"], "review")
        self.assertFalse(x["review_queue"])
        self.request("a", "operations_reviewer", "review_exception", 422, **args)

    def test_clinical_revision(self):
        f = self.fixture
        f.do(
            "assessment",
            risks="test",
            allergies="test",
            current_medication="test",
            functional_status="test",
            emergency_plan="test",
            follow_up_date=f.day,
            protocol_reference="signed",
        )
        f.do("plan", **dict.fromkeys(care.areas.split(), "Approved plan"))
        f.do("sign_plan", signature_reference="signed")
        self.request("a", "admin", "review_plan", 403, decision="Approve", review="x")
        self.request(
            "operator",
            "clinical_reviewer",
            "review_plan",
            422,
            decision="Approve",
            review="x",
        )
        x = self.request(
            "b", "clinical_reviewer", "review_plan", decision="Approve", review="x"
        )
        self.assertEqual(x["decisions"][0]["target"], "plan-1")
        self.assertEqual(x["decisions"][0]["authority"], "clinical_reviewer")
        self.assertFalse(x["review_queue"])
