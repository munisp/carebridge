import json, os, unittest, uuid
from unittest.mock import patch
from test_app import main, d
import care, exchange, family
from flask import g
from werkzeug.exceptions import Forbidden


class Care(unittest.TestCase):
    def setUp(self):
        self.t = main.today()
        self.s = d.seed(self.t)
        self.r = self.s["items"][0]
        self.v = family.linked(self.s, self.r)
        self.c = self.r.setdefault("care", {})

    def do(self, action, **fields):
        care.apply(
            self.s,
            action,
            dict(id=self.r["id"], **fields),
            self.t,
            "sample",
            "operator",
            "demo",
        )

    def plan(self):
        self.do("plan", **dict.fromkeys(care.areas.split(), "Documented"))

    def visit(self, finish=True):
        self.plan()
        d.apply(
            self.s,
            "confirm",
            dict(id=self.r["id"], date=str(self.t), confirmation="Visit"),
            self.t,
        )
        with self.assertRaises(ValueError):
            self.do("arrive", latitude="6", longitude="3", identity_reference="abc")
        dates = dict.fromkeys(care.forms["certify"]["fields"][2:-1], str(self.t))
        self.do(
            "certify",
            provider=self.v["id"],
            references="A,B,C",
            evidence="File",
            **dates
        )
        self.do("arrive", latitude="6", longitude="3", identity_reference="abc")
        if finish:
            self.do("finish", tasks="All", exceptions="None", evidence="EVV-1")

    def test_dispute(self):
        self.visit()
        self.do("confirm_visit", decision="Dispute", comment="Late")
        with self.assertRaises(ValueError):
            self.do("authorize", review="pass", amount_USD="40")
        case = self.c["cases"][0]["id"]
        self.do("acknowledge", case=case, owner="Lead")
        self.do(
            "resolve",
            case=case,
            investigation="verified",
            correction="rescheduled",
            review="lead",
        )
        self.do("confirm_visit", decision="Accept", comment="OK")
        self.do("authorize", review="pass", amount_USD="40")
        self.assertEqual(self.r["visits"][0]["evv"]["authorized"], 4000)
        self.assertIsNone(self.r["booking"])

    def test_score_and_hold(self):
        self.do("score", provider=self.v["id"], **dict.fromkeys(care.weights, "95"))
        self.assertEqual(self.v["carer"]["scores"][0]["band"], "Platinum")
        self.do("incident", severity="Critical", report="Review")
        self.assertFalse(family.active(self.v, self.t))

    def test_funding(self):
        for x in range(5):
            self.do("pledge", payer=str(x), country="US", share_percent="20")
        self.do(
            "propose",
            purpose="Procedure",
            total_USD="3000.01",
            deposit_USD="600",
            months="12",
            agreement="Partner",
        )
        prop = self.c["proposals"][0]
        for x in range(5):
            self.do("vote", payer=str(x), proposal=prop["id"], decision="Yes")
            with self.assertRaises(ValueError):
                self.do("vote", payer=str(x), proposal=prop["id"], decision="Yes")
        bills = self.c["invoices"]
        self.assertEqual(len(bills), 65)
        self.assertEqual(sum(x["amount"] for x in bills), 300001)
        p = dict(paid_USD="120", evidence="E", processor_reference="r1")
        self.do("receipt", invoice=bills[0]["id"], **p)
        with self.assertRaises(ValueError):
            self.do("receipt", invoice=bills[1]["id"], **p)
        with main.app.test_request_context():
            g.assignment = "different"
            row = care.project(self.s, "sponsor", "1", self.t)["members"][0]
            self.assertEqual(len(row["data"]["invoices"]), 13)
            self.assertNotIn("records", row["data"])
            self.assertNotIn("agreement", row["data"]["proposals"][0])

    def home(self, name):
        p = dict.fromkeys(care.forms["register"]["fields"], "Verified")
        p.update(
            name=name,
            beds="1",
            model="Managed",
            tier="Assisted",
            inspection_expiry=str(self.t),
        )
        self.do("register", **p)
        return self.s["homes"][-1]["id"]

    def test_living(self):
        h = self.home("Lagos")
        self.plan()
        self.do("admit", home=h, bed="1", authorization="A")
        self.do("round", category="Meal", note="Lunch")
        self.do("rent", period=str(self.t)[:7])
        self.assertEqual(self.c["invoices"][0]["amount"], 70000)
        with self.assertRaises(ValueError):
            self.do("rent", period=str(self.t)[:7])
        self.do("inventory", home=h, item="S", quantity="3", reorder="5")
        self.assertIn("Procurement", [x[1] for x in care.tasks(self.s, self.t)])
        self.do("purchase", home=h, item="S", quantity="4", cost_USD="1", evidence="P")
        self.assertNotIn("Procurement", [x[1] for x in care.tasks(self.s, self.t)])
        first = self.r
        self.r = self.s["items"][1]
        self.plan()
        with self.assertRaises(ValueError):
            self.do("admit", home=h, bed="1", authorization="B")
        self.r = first
        self.do("transfer", home=self.home("Abuja"), bed="1", authorization="Transfer")
        with main.app.test_request_context():
            g.assignment = h
            self.assertFalse(care.scope(self.s, "facility", "example"))
        self.do("discharge", handoff="Signed")
        self.assertFalse(care.assigned_home(self.r))

    @patch.dict(
        os.environ,
        FHIR_TENANT="sample",
        FHIR_URL="https://example.invalid",
        FHIR_TOKEN="fake",
        SMART_CLIENT_ID="",
    )
    @patch("exchange.http")
    def test_fhir(self, http):
        self.do("link", patient="p1", evidence="authorization")
        with self.assertRaises(ValueError):
            self.do("import", resource="Observation")
        self.do(
            "allow_exchange", permission="Import and export", expires_date=str(self.t)
        )
        obs = dict(
            resourceType="Observation",
            status="final",
            code={"text": "Test"},
            subject={"reference": "Patient/p1"},
        )
        self.do("document", FHIR_JSON=json.dumps(obs))
        record = self.c["records"][0]["id"]
        http.return_value = {}
        self.do("export", record=record)
        self.assertIn("If-None-Exist", http.call_args.kwargs["headers"])
        with self.assertRaises(ValueError):
            self.do("export", record=record)
        http.return_value = dict(
            resourceType="Bundle", entry=[dict(resource=dict(obs, id="o1"))]
        )
        for _ in range(2):
            self.do("import", resource="Observation")
        self.assertEqual(len(self.c["records"]), 2)
        http.return_value["entry"][0]["resource"]["subject"] = {
            "reference": "Patient/wrong"
        }
        with self.assertRaises(ValueError):
            self.do("import", resource="Observation")

    def test_desk(self):
        client = main.app.test_client()
        x = client.get("/desk").json
        p = dict(
            rev=x["rev"],
            action="note",
            fields=dict(id=x["members"][0]["id"], category="Referral", note="Fixture"),
        )
        h = {"Idempotency-Key": str(uuid.uuid4())}
        for _ in range(2):
            y = client.post("/desk", json=p, headers=h)
            self.assertEqual(y.status_code, 200, y.data)
            self.assertEqual(y.json["rev"], x["rev"] + 1)
        with self.assertRaises(Forbidden):
            care.apply(self.s, "authorize", {}, self.t, "a", "b", "sponsor")

    def test_terms(self):
        for plan in (
            "Gold",
            "Platinum",
            "Concierge",
            "PremiumQuarterly",
            "PremiumHalfYear",
            "PremiumAnnual",
        ):
            r = self.s["items"][-1]
            r["plan"] = plan
            d.apply(self.s, "consent", dict(id=r["id"], proof="Consent"), self.t)
            d.apply(self.s, "settle", dict(id=r["id"], ref=plan), self.t)
            self.assertEqual(
                r["renew"], str(self.t + care.dt.timedelta(days=d.terms.get(plan, 30)))
            )
            self.s = d.seed(self.t)

    def test_household(self):
        child = self.s["items"][2]
        child.update(state="Payment due", consent="verified", sponsor=self.r["sponsor"])
        with self.assertRaises(ValueError):
            self.do("cover", dependent=child["id"], authorization="Ref")
        self.r["plan"] = "Gold"
        self.do("cover", dependent=child["id"], authorization="Ref")
        self.assertEqual(child["state"], "Active")
        d.apply(self.s, "cancel", dict(id=self.r["id"], reason="withdrawn"), self.t)
        d.sync_household(self.s)
        self.assertEqual(child["state"], "Renewal due")
        self.assertFalse(child.get("parent"))

    def test_mar(self):
        self.visit(False)
        self.do(
            "order",
            medicine="Fixture",
            directions="Signed plan",
            start_date=str(self.t),
            stop_date=str(self.t),
            signed_order="S-1",
        )
        order = self.c["orders"][0]["id"]
        args = dict(
            order=order,
            scheduled_time=str(self.t) + "T09:00:00+01:00",
            result="Held",
            witness="W",
            note="Review",
        )
        self.do("medication_record", **args)
        self.assertTrue(self.c["cases"])
        with self.assertRaises(ValueError):
            self.do("medication_record", **args)
        self.do("stop_order", order=order, reason="Review")
        args["scheduled_time"] = str(self.t) + "T10:00:00+01:00"
        with self.assertRaises(ValueError):
            self.do("medication_record", **args)

    @patch.dict(
        os.environ, PAYMENT_TENANT="sample", PAYSTACK_KEY="test", FLUTTERWAVE_KEY="test"
    )
    @patch("exchange.http")
    def test_processor(self, http):
        for name in ["Paystack", "Flutterwave"]:
            care.invoice(self.c, "sibling", 234, self.t, "Ref")
            bill = self.c["invoices"][-1]
            ref = "cb-" + bill["id"]
            response = (
                dict(status="success", reference=ref, amount=234)
                if name == "Paystack"
                else dict(status="successful", tx_ref=ref, amount=2.34)
            )
            http.return_value = dict(data=dict(**response, id=1, currency="NGN"))
            with self.assertRaises(ValueError):
                self.do("verify_payment", invoice=bill["id"], processor=name)
            http.return_value["data"]["currency"] = "USD"
            self.do("verify_payment", invoice=bill["id"], processor=name)
            self.assertEqual(bill["status"], "Reconciled")

    @patch.dict(
        os.environ,
        OPENEHR_TENANT="sample",
        OPENEHR_TOKEN="test",
        OPENEHR_URL="https://example.invalid",
    )
    @patch("exchange.http")
    def test_openehr(self, http):
        eid, comp = str(uuid.uuid4()), str(uuid.uuid4())
        self.do("link_ehr", ehr=eid, evidence="A")
        http.return_value = {
            "_type": "COMPOSITION",
            "uid": {"value": comp + "::example.org::1"},
        }
        self.do("allow_exchange", permission="Import", expires_date=str(self.t))
        self.do("composition", composition=comp)
        self.assertEqual(len(self.c["compositions"]), 1)
        self.assertIn(eid, http.call_args.args[1])
        with self.assertRaises(ValueError):
            self.do("composition", composition=str(uuid.uuid4()))

    def test_secondary_sponsor(self):
        self.do("pledge", payer="user", share_percent="100", country="US")
        with main.app.test_request_context():
            g.assignment = "different"

            def summary():
                return care.project(self.s, "sponsor", "user", self.t)["members"][0][
                    "data"
                ].get("authorized_summary")

            self.assertFalse(summary())
            self.do("share_updates", payer="user", expires_date=str(self.t))
            self.assertEqual(summary()["name"], self.r["name"])
            self.do("revoke_updates", payer="user")
            self.assertFalse(summary())

    def test_assigned_handoff(self):
        import time

        tenant = uuid.uuid4().hex
        s, rev = main.change(tenant, "setup")
        m = s["items"][0]
        subject = m["id"]
        v = family.linked(s, m)
        main.change(
            tenant,
            "admin",
            "confirm",
            dict(id=subject, date=str(self.t), confirmation="C"),
        )
        with main.db() as q:
            q(
                "INSERT INTO contracts(ref,tenant,subject,plan,status,until_at) VALUES(?,?,?,?,?,?)",
                (tenant, tenant, subject, "Premium", "paid", int(time.time()) + 86400),
            )
        principals = {
            "provider": v["id"],
            "caregiver": v["carer"]["id"],
            "admin": "staff",
            "beneficiary": subject,
            "sponsor": subject,
        }
        client = main.app.test_client()

        def submit(role, a=None, expect=200, **p):
            def identity():
                g.assignment = principals[role]
                return (
                    tenant,
                    role,
                    [role, "quality_reviewer"] if role == "admin" else [role],
                )

            with patch.object(main, "identity", identity), patch.object(
                main, "issuer", "https://example.invalid"
            ):
                x = client.get("/desk").json
                if not a:
                    return x
                y = client.post(
                    "/desk",
                    json=dict(action=a, fields=dict(id=subject, **p), rev=x["rev"]),
                    headers={"Idempotency-Key": uuid.uuid4().hex},
                )
                self.assertEqual(y.status_code, expect, y.data)
                return y.json

        submit("provider", "plan", **dict.fromkeys(care.areas.split(), "Signed"))
        submit(
            "admin",
            "certify",
            provider=v["id"],
            references="r1,r2,r3",
            evidence="file",
            **dict.fromkeys(care.forms["certify"]["fields"][2:-1], str(self.t))
        )
        submit(
            "caregiver",
            "arrive",
            latitude="6",
            longitude="3",
            identity_reference="proof",
        )
        submit(
            "caregiver", "finish", tasks="reviewed", exceptions="None", evidence="Ref"
        )
        submit("sponsor", "confirm_visit", expect=403, decision="Accept", comment="ok")
        self.assertNotIn("latitude", json.dumps(submit("sponsor")))
        submit("beneficiary", "confirm_visit", decision="Accept", comment="ok")
        out = submit("admin", "authorize", amount_USD="40", review="Done")
        self.assertEqual(out["members"][0]["data"]["completed"], 1)
        self.assertEqual(submit("caregiver")["members"], [])

    @patch("exchange.http")
    def test_smart(self, http):
        import tempfile, jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives import serialization as ser

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        endpoint = "https://example.invalid/token"
        with tempfile.NamedTemporaryFile() as f:
            f.write(
                key.private_bytes(
                    ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
                )
            )
            f.flush()
            with patch.dict(
                os.environ,
                SMART_CLIENT_ID="sample",
                SMART_TOKEN_URL=endpoint,
                SMART_KEY_FILE=f.name,
                SMART_SCOPES="system/Observation.rs",
                SMART_KEY_ID="fixture",
            ):
                http.side_effect = [
                    dict(token_endpoint=endpoint),
                    dict(access_token="test"),
                ]
                self.assertEqual(
                    exchange.headers("https://example.invalid")["Authorization"],
                    "Bearer test",
                )
                proof = http.call_args.kwargs["data"]["client_assertion"]
                self.assertEqual(
                    jwt.decode(
                        proof, key.public_key(), algorithms=["RS384"], audience=endpoint
                    )["iss"],
                    "sample",
                )
