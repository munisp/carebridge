import time, uuid, datetime as dt, unittest, json, hashlib, hmac, os
from unittest.mock import patch
from test_app import main
import automation as A, logistics as L, simulation, monitoring, care, family


class Automation(unittest.TestCase):
    def setUp(self):
        self.t = uuid.uuid4().hex
        self.s, _ = main.change(self.t, "operator")
        self.mid = self.s["items"][0]["id"]
        self.day = str(main.today())
        self.pid = self.s["providers"][0]["id"]

    def tearDown(self):
        with main.db() as q:
            for table in (
                "jobs",
                "operations",
                "spaces",
                "responses",
                "journals",
                "devices",
                "deliveries",
                "events",
                "live_rooms",
            ):
                q("DELETE FROM " + table + " WHERE tenant=?", (self.t,))

    def do(self, action, **fields):
        self.s, _ = main.change(
            self.t,
            "reviewer" if action == "clear" else "operator",
            "desk." + action,
            dict(id=self.mid, **fields),
            key=uuid.uuid4().hex,
            roles=["admin", "screening_reviewer"] if action == "clear" else ["admin"],
        )
        return self.s["items"][0].get("care", {})

    def work(self, handler=simulation.process, urgent=False):
        L.work(main.db, main.dsn, handler, urgent, only=self.t)
        self.s, _ = main.change(self.t, "scheduler", "tick", {})
        return self.s["items"][0].get("care", {})

    def network(self, index=0):
        pid = self.s["providers"][index]["id"]
        self.do(
            "certify",
            provider=pid,
            **dict.fromkeys(care.forms["certify"]["fields"][2:-1], self.day),
            references="a,b,c",
            evidence="checked"
        )
        self.do(
            "screen",
            provider=pid,
            candidate_reference="candidate",
            consent_reference="Consent",
        )
        self.assertFalse(family.active(self.s["providers"][index], main.today()))
        self.work()
        self.do("clear", provider=pid, review="signed")
        self.do(
            "availability",
            provider=pid,
            service="Visit coordination",
            visit_date=self.day,
            slot="Morning",
            latitude=str(6 + index / 100),
            longitude="3",
        )

    def reserve(self):
        self.do(
            "reserve_slot",
            service="Visit coordination",
            earliest_date=self.day,
            latest_date=self.day,
            latitude="6",
            longitude="3",
            radius_km="10",
        )

    def visit(self):
        self.network()
        self.reserve()
        self.do(
            "assessment",
            risks="review",
            allergies="review",
            current_medication="review",
            functional_status="review",
            emergency_plan="signed",
            follow_up_date=self.day,
            protocol_reference="test",
        )
        self.do("plan", **dict.fromkeys(care.areas.split(), "test"))
        self.do("sign_plan", signature_reference="signed")
        with self.assertRaises(ValueError):
            self.do("arrive", latitude="6", longitude="3", identity_reference="check")
        self.do("review_plan", decision="Approve", review="verified")
        with self.assertRaises(ValueError):
            self.do("arrive", latitude="8", longitude="3", identity_reference="check")
        self.do("arrive", latitude="6", longitude="3", identity_reference="check")
        self.do("finish", tasks="completed", exceptions="none", evidence="signed")
        self.do("confirm_visit", decision="Accept", comment="completed")
        self.do("authorize", amount_USD="50", review="approved")
        self.assertNotIn("latitude", json.dumps(main.display(self.s)))
        return self.s["items"][0]["visits"][0]["receipt"]

    def test_settlement(self):
        receipt = self.visit()
        self.do("pledge", payer="sponsor", country="US", share_percent="100")
        c = self.do(
            "propose",
            purpose="care",
            total_USD="50",
            deposit_USD="0",
            months="0",
            agreement="signed",
        )
        c = self.do(
            "vote", payer="sponsor", proposal=c["proposals"][0]["id"], decision="Yes"
        )
        bill = c["invoices"][0]["id"]
        self.do("checkout", invoice=bill)
        with self.assertRaises(ValueError):
            self.do("checkout", invoice=bill)
        self.work()
        self.do(
            "release_transfer", invoice=bill, visit=receipt, destination="acct_demo"
        )
        self.work()
        self.work()
        with self.assertRaises(ValueError):
            self.do(
                "release_transfer", invoice=bill, visit=receipt, destination="acct_demo"
            )
        with main.db() as q:
            self.assertEqual(
                sorted(x["cents"] for x in L.finance(q, self.t)), [5000, 5000]
            )
        self.assertTrue(
            self.s["items"][0]["visits"][0]["settlement"].startswith("SIM-")
        )

    def test_replacement_and_expiry(self):
        self.network()
        self.network(2)
        self.reserve()
        b = self.s["items"][0]["booking"]
        self.assertEqual(b["carer"], self.s["providers"][0]["carer"]["id"])
        self.do("withdraw_slot", provider=self.pid, availability=b["slot_id"])
        self.assertEqual(
            self.s["items"][0]["booking"]["carer"],
            self.s["providers"][2]["carer"]["id"],
        )
        self.assertFalse(
            A.qualified(self.s["providers"][2], main.today() + dt.timedelta(days=95))
        )

    def test_negative_screen(self):
        self.network()
        self.do(
            "screen",
            provider=self.pid,
            candidate_reference="test",
            consent_reference="test",
        )

        def fail(*args):
            result = simulation.process(*args)
            result["checks"]["criminal"] = False
            return result

        self.work(fail)
        with self.assertRaises(ValueError):
            self.do("clear", provider=self.pid, review="approve")
        self.assertFalse(family.active(self.s["providers"][0], main.today()))

    def test_call(self):
        self.do("incident", severity="Critical", report="test")
        with main.db() as q:
            L.escalate(q, int(time.time()) + 62)
            L.escalate(q, int(time.time()) + 190)
            incident = L.open_cases(q, self.t)[0]
            self.assertEqual(incident["level"], 2)
        ref = incident["id"]
        p = dict(
            emergency=ref,
            service="Hospital",
            destination_reference="local reference",
            authorization="call record",
        )
        with self.assertRaises(ValueError):
            self.do("dispatch", **p)
        self.do("take_call", emergency=ref)
        self.do("dispatch", **p)
        self.do("dispatch", **p)
        self.work(urgent=True)
        with main.db() as q:
            self.assertEqual(
                [x["state"] for x in L.history(q, self.t) if x["kind"] == "dispatch"],
                ["confirmed"],
            )
        self.do("close_call", emergency=ref, handoff="signed", outcome="received")
        with main.db() as q:
            self.assertEqual(L.open_cases(q, self.t), [])

    def test_telemetry(self):
        dev = "sensor1"
        with main.db() as q:
            monitoring.save(
                q, self.t, self.mid, dict(allowed=["alerts"], wearable=True)
            )
        self.do("pair", device=dev)
        key = "test" * 12
        client = main.app.test_client()
        now = str(int(time.time()))
        config = json.dumps({dev: dict(tenant=self.t, member=self.mid, key=key)})

        def send(seq, good=True):
            obs = dict(
                resourceType="Observation",
                subject=dict(reference="Patient/" + self.mid),
                status="final",
                code=dict(coding=[dict(system="http://loinc.org", code="8867-4")]),
                effectiveDateTime=dt.datetime.now(dt.timezone.utc).isoformat(),
                valueQuantity=dict(
                    value=70, system="http://unitsofmeasure.org", code="/min"
                ),
            )
            body = json.dumps(dict(sequence=seq, readings=[obs]))
            sig = hmac.new(
                key.encode(), (now + "." + dev + "." + body).encode(), hashlib.sha256
            ).hexdigest()
            return client.post(
                "/telemetry",
                data=body,
                content_type="application/json",
                headers={
                    "X-Sent-At": now,
                    "X-Device": dev,
                    "X-Signature": sig if good else "bad",
                },
            )

        with patch.dict(
            os.environ,
            DEVICE_GATEWAYS=config,
            REVIEWED_RULES=json.dumps(
                {
                    self.t: {
                        self.mid: {
                            "8867-4": dict(
                                review="fixture",
                                until=self.day,
                                samples=2,
                                window_seconds=30,
                                above=69,
                            )
                        }
                    }
                }
            ),
        ):
            self.assertEqual(send(1, False).status_code, 403)
            self.assertEqual(send(1).json, {"accepted": 1})
            self.assertEqual(send(1).status_code, 409)
            self.assertEqual(send(2).status_code, 200)
            with main.db() as q:
                self.assertEqual(len(L.open_cases(q, self.t)), 1)
            self.do("disconnect")
            self.assertEqual(send(3).status_code, 409)

    def test_hie(self):
        self.do("link", patient="p1", evidence="A")
        self.do("allow_exchange", permission="Import and export", expires_date=self.day)
        self.do("start_sync", interval_minutes="15")
        records = self.work()["records"]
        self.assertEqual(len(records), 1)
        c = self.do(
            "document",
            FHIR_JSON=json.dumps(
                dict(
                    resourceType="Observation",
                    subject={"reference": "Patient/p1"},
                    status="final",
                    code={"text": "test"},
                )
            ),
        )
        self.do("publish", record=c["records"][-1]["id"], approval="signed")
        self.do("stop_exchange")

        def never(*args):
            raise AssertionError("must cancel")

        self.assertFalse(self.work(never)["records"][-1].get("sent"))
        with main.db() as q:
            self.assertIn("cancelled", [x["state"] for x in L.history(q, self.t)])

    def test_business(self):
        self.do(
            "lead",
            name="Pilot",
            city="Lagos",
            sponsor="Family",
            plan="Gold",
            contact_reference="customer",
            consent_reference="C",
        )
        self.work()
        self.do("convert", lead=self.s["leads"][0]["id"])
        self.assertEqual(self.s["items"][-1]["state"], "Consent needed")
        p = dict.fromkeys(care.forms["register"]["fields"], "fixture")
        p.update(beds="5", model="Managed", tier="Assisted", inspection_expiry=self.day)
        self.do("register", **p)
        h = self.s["homes"][0]["id"]
        self.do("inventory", home=h, item="supplies", quantity="1", reorder="3")
        self.do(
            "approve_purchase",
            home=h,
            item="supplies",
            quantity="5",
            cost_USD="20",
            supplier_reference="vendor",
        )
        self.work()
        order = self.s["homes"][0]["orders"][0]["id"]
        self.do("receive_purchase", order_id=order, delivery_reference="test")
        self.assertEqual(self.s["homes"][0]["stock"]["supplies"]["count"], 6)
        with self.assertRaises(ValueError):
            self.do("receive_purchase", order_id=order, delivery_reference="test")

    @patch.dict(
        os.environ, STRIPE_KEY="sk_test_fixture", PUBLIC_URL="https://example.invalid"
    )
    @patch("billing.remote")
    @patch("logistics.stripe_get")
    def test_stripe(self, get, remote):
        remote.return_value = dict(
            id="cs_test_1", url="https://checkout.stripe.com/fixture", livemode=False
        )
        pending = L.stripe_order("order", "checkout", dict(amount=100), {})
        get.side_effect = [
            dict(
                id="cs_test_1",
                client_reference_id="order",
                currency="usd",
                amount_total=100,
                livemode=False,
                status="complete",
                payment_status="paid",
                payment_intent="pi_test",
            ),
            dict(
                amount_received=100,
                currency="usd",
                status="succeeded",
                latest_charge="ch_test",
            ),
        ]
        self.assertEqual(
            L.stripe_order("order", "checkout", dict(amount=100), pending)["reference"],
            "ch_test",
        )
        remote.return_value = dict(
            transfer_group="transfer",
            destination="acct_1",
            source_transaction="ch_test",
            id="tr_test",
            amount=100,
            currency="usd",
            livemode=False,
        )
        payload = dict(amount=100, destination="acct_1", charge="ch_test")
        self.assertEqual(
            L.stripe_order("transfer", "transfer", payload, {})["reference"], "tr_test"
        )
        remote.return_value["amount"] = 99
        with self.assertRaises(ValueError):
            L.stripe_order("transfer", "transfer", payload, {})

    def test_timeout_review(self):
        self.do(
            "lead",
            name="Review",
            city="Lagos",
            sponsor="Family",
            plan="Gold",
            contact_reference="customer",
            consent_reference="C",
        )
        keys = []

        def outage(oid, *rest):
            keys.append(oid)
            raise TimeoutError()

        with self.assertLogs(level="WARNING"):
            for _ in range(6):
                with main.db() as q:
                    q("UPDATE operations SET due=0 WHERE tenant=?", (self.t,))
                L.work(main.db, main.dsn, outage, only=self.t)
        self.assertEqual(len(keys), 5)
        self.assertEqual(len(set(keys)), 1)
        with main.db() as q:
            self.assertEqual(L.history(q, self.t)[0]["state"], "review")

    def test_governance_and_screening_enforcement(self):
        with patch.dict(os.environ, MODE="deployed"):
            self.assertFalse(family.active(self.s["providers"][0], main.today()))
            for action, required in A.privileges.items():
                self.assertFalse(A.authorized(action, ["admin"]))
                self.assertTrue(A.authorized(action, ["admin", required]))
            with self.assertRaises(ValueError):
                A.gate(self.s, "arrive", {"id": self.mid}, main.today())
            self.network()
            self.assertTrue(family.active(self.s["providers"][0], main.today()))
        self.do(
            "assessment",
            risks="test",
            allergies="test",
            current_medication="test",
            functional_status="test",
            emergency_plan="test",
            follow_up_date=self.day,
            protocol_reference="signed",
        )
        self.do("plan", **dict.fromkeys(care.areas.split(), "Reviewed"))
        self.do("sign_plan", signature_reference="signed")
        self.do("review_plan", decision="Approve", review="test")
        self.assertTrue(A.approved(self.s["items"][0]["care"]))
        c = self.do("plan", **dict.fromkeys(care.areas.split(), "Revised"))
        self.assertFalse(A.approved(c))

    @patch.dict(
        os.environ, PARTNER_URL="https://partner.invalid", PARTNER_KEY="fixture"
    )
    @patch("logistics.requests.post")
    def test_partner(self, request):
        with patch.dict(os.environ, AUTOMATION_TENANT=self.t):
            request.return_value.status_code = 200
            request.return_value.json.return_value = dict(
                id="wrong", status="confirmed", reference="partner"
            )
            with self.assertRaises(ValueError):
                L.execute("one", self.t, self.mid, "dispatch", {}, {})
            request.return_value.json.return_value = dict(
                id="one", status="confirmed", reference="partner"
            )
            self.assertEqual(
                L.execute("one", self.t, self.mid, "dispatch", {}, {})["reference"],
                "partner",
            )
            self.assertEqual(
                request.call_args.kwargs["headers"]["Idempotency-Key"], "one"
            )
            request.return_value.json.return_value = dict(id="one", status="pending")
            self.assertTrue(
                L.execute("one", self.t, self.mid, "dispatch", {}, {})["pending"]
            )

    @patch.dict(
        os.environ,
        FHIR_TOKEN="test",
        FHIR_URL="https://example.invalid/fhir",
        SMART_CLIENT_ID="",
    )
    @patch("exchange.http")
    def test_sync_pages(self, http):
        import exchange

        with patch.dict(os.environ, FHIR_TENANT=self.t):

            def page(i, url=None):
                return dict(
                    resourceType="Bundle",
                    entry=[
                        dict(
                            resource=dict(
                                resourceType="Condition",
                                id=str(i),
                                subject=dict(reference="Patient/p1"),
                            )
                        )
                    ],
                    link=[dict(relation="next", url=url)] if url else [],
                )

            c = dict(patient="p1")
            http.side_effect = [page(1, "?page=2"), page(2)]
            exchange.run(c, "import", dict(resource="Condition"), self.t, "actor")
            self.assertEqual(len(c["records"]), 2)
            http.side_effect = [page(3, "https://other.invalid/?page=4")]
            with self.assertRaises(ValueError):
                exchange.run(c, "import", dict(resource="Condition"), self.t, "actor")
            self.assertEqual(len(c["records"]), 2)
