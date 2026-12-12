from test_app import main
import time, datetime as dt, unittest, uuid, os, json
from unittest.mock import patch, Mock
from flask import g
import alerts, monitoring as m


class Live(unittest.TestCase):
    def setUp(self):
        self.tenant = uuid.uuid4().hex
        self.s, _ = main.change(self.tenant, "test")
        self.r = self.s["items"][0]
        self.id = self.r["id"]
        self.visit = self.r["booking"]["carer"]
        self.url = "/live/" + self.id
        self.c = main.app.test_client()
        self.phone = "+12025550101"
        self.actor = "sponsor"
        # live services close over identity, so substitute only the verified identity boundary
        from flask import Flask

        app = Flask("isolated")

        def identity():
            g.assignment = self.visit if self.who == "caregiver" else self.id
            g.phone = self.phone
            return (
                self.tenant,
                self.actor if self.who == "sponsor" else self.who,
                [self.who],
            )

        m.install(app, main.db, identity, main.dsn)
        self.c = app.test_client()
        self.req("beneficiary", "permissions", allow=["video", "location", "alerts"])

    def req(self, who, a=None, expect=200, **kw):
        self.who = who
        r = (
            self.c.get(self.url)
            if not a
            else self.c.post(self.url, json=dict(action=a, **kw))
        )
        self.assertEqual(r.status_code, expect, r.data)
        return r.json

    def enroll(self):
        self.req("sponsor", "subscribe", optIn=True, channels=["WhatsApp", "SMS"])

    def begin(self):
        main.change(
            self.tenant,
            "tester",
            "confirm",
            dict(id=self.id, date=str(main.today()), confirmation="ok"),
        )
        main.change(
            self.tenant, "tester", "progress", dict(id=self.id, stage="Arrived")
        )

    def gps(self, expect=200):
        self.req(
            "caregiver",
            "gps",
            expect,
            at=time.time(),
            lat=6.5,
            lon=3.4,
            accuracy=8,
            consent=True,
        )

    def test_location(self):
        self.gps(422)
        self.begin()
        self.gps()
        self.assertEqual(self.req("sponsor")["gps"]["accuracy"], 8)
        self.req("caregiver", "gpsOff")
        self.assertNotIn("gps", self.req("sponsor"))
        self.gps()
        main.change(
            self.tenant, "tester", "progress", dict(id=self.id, stage="Visit ended")
        )
        self.assertNotIn("gps", self.req("sponsor"))
        self.gps(422)

    def test_other_caregiver(self):
        self.begin()
        self.visit = "wrong"
        self.gps(403)

    def test_gps_expiry(self):
        self.begin()
        self.gps()
        with patch("time.time", return_value=time.time() + 100):
            self.assertNotIn("gps", self.req("sponsor"))

    def test_signaling(self):
        self.req("sponsor", "offer", sdp="v=0 demo")
        c = self.req("beneficiary")["call"]
        cid = c["id"]
        self.req("sponsor", "answer", 422, call=cid, sdp="v=0 a")
        self.req("beneficiary", "answer", call=cid, sdp="v=0 b")
        self.assertEqual(self.req("sponsor")["call"]["answer"], "v=0 b")
        self.actor = "second"
        self.assertNotIn("call", self.req("sponsor"))
        self.req("beneficiary", "hangup", call=cid)
        self.assertNotIn("call", self.req("sponsor"))

    def test_vitals(self):
        p = dict(at=time.time(), bpm=80)
        self.req("beneficiary", "observe", 422, reading=p)
        self.req("beneficiary", "wearable", enabled=True)
        self.req("sponsor", "observe", 403, reading=p)
        self.req("beneficiary", "observe", reading=p)
        self.req("beneficiary", "observe", 422, reading=dict(p, at=time.time() - 180))
        self.assertEqual(self.req("sponsor")["readings"][0]["value"], 80)
        self.req("beneficiary", "wearable", enabled=False)
        self.assertFalse(self.req("sponsor")["readings"])

    def test_fhir(self):
        self.req("beneficiary", "wearable", enabled=True)
        p = dict(
            resourceType="Observation",
            status="final",
            code=dict(coding=[dict(system="http://loinc.org", code="59408-5")]),
            subject=dict(reference="Patient/" + self.id),
            valueQuantity=dict(value=97, system="http://unitsofmeasure.org", code="%"),
            effectiveDateTime=dt.datetime.now(dt.timezone.utc).isoformat(),
        )
        self.req("beneficiary", "observe", reading=p)
        self.assertEqual(self.req("sponsor")["readings"][0]["source"], "FHIR")
        p["subject"]["reference"] = "Patient/other"
        self.req("beneficiary", "observe", 422, reading=p)

    def test_manual_alert(self):
        self.enroll()
        self.actor = "second"
        self.phone = "+12025550102"
        self.enroll()
        x = self.req("beneficiary", "sos")
        self.assertEqual(sum(d["count"] for d in x["delivery"]), 4)
        self.assertTrue(all(d["status"] == "simulated" for d in x["delivery"]))
        self.assertEqual(self.req("beneficiary", "sos")["incident"], x["incident"])
        self.req("sponsor", "ack", incident=x["incident"]["id"])
        self.assertIn("ack", self.req("beneficiary")["incident"])

    def test_no_contacts(self):
        self.phone = None
        self.req("sponsor", "subscribe", 422, optIn=True, channels=["SMS"])
        self.assertEqual(self.req("beneficiary", "sos")["delivery"], [])

    def test_automatic(self):
        self.enroll()
        self.req("beneficiary", "wearable", enabled=True)
        plan = {
            self.tenant: {
                self.id: {
                    "8867-4": dict(
                        review="Synthetic test",
                        samples=2,
                        above=1,
                        until=str(main.today()),
                        window_seconds=60,
                    )
                }
            }
        }
        with patch.dict(os.environ, {"REVIEWED_RULES": json.dumps(plan)}):
            for i in (2, 1):
                self.req(
                    "beneficiary", "observe", reading=dict(bpm=77, at=time.time() - i)
                )
        self.assertEqual(self.req("sponsor")["incident"]["kind"], "Device rule")

    def test_mock_provider(self):
        self.enroll()
        with patch("alerts.enabled", return_value=True), patch(
            "alerts.send", return_value=Mock(sid="fixture")
        ) as sms, patch("alerts.poll", return_value="delivered"):
            self.req("beneficiary", "sos")
            alerts.run(main.db, main.dsn)
            self.assertEqual(sms.call_count, 2)
            with main.db() as q:
                q("UPDATE deliveries SET due=0 WHERE tenant=?", (self.tenant,))
            alerts.run(main.db, main.dsn)
            self.assertTrue(
                all(
                    r["status"] == "delivered"
                    for r in self.req("beneficiary")["delivery"]
                )
            )

    def test_unsubscribe(self):
        self.enroll()
        with patch("alerts.enabled", return_value=True), patch("alerts.send") as send:
            self.req("beneficiary", "sos")
            self.req("sponsor", "subscribe", channels=[])
            alerts.run(main.db, main.dsn)
            send.assert_not_called()

    def test_stop_all(self):
        self.enroll()
        self.req("sponsor", "offer", sdp="v=0 demo")
        main.change(self.tenant, "test", "unshare", dict(id=self.id))
        self.assertEqual(self.req("sponsor"), {"shared": False})
        with main.db() as q:
            self.assertIsNone(
                q(
                    "SELECT body FROM live_rooms WHERE tenant=?", (self.tenant,)
                ).fetchone()
            )

    def test_provider_payloads(self):
        with patch.dict(
            os.environ,
            dict(
                WA_FROM="+12025550111",
                SMS_FROM="+12025550112",
                WA_TEMPLATE_SID="HXfixture",
            ),
        ), patch.object(alerts, "client") as factory:
            alerts.send("WhatsApp", self.phone)
            alerts.send("SMS", self.phone)
            wa, sms = factory.return_value.messages.create.call_args_list
            self.assertEqual(wa.kwargs["to"], "whatsapp:" + self.phone)
            self.assertEqual(wa.kwargs["content_sid"], "HXfixture")
            self.assertNotIn("body", wa.kwargs)
            self.assertEqual(sms.kwargs["to"], self.phone)
            self.assertNotIn(self.id, sms.kwargs["body"])

    def test_unknown_not_retried(self):
        self.enroll()
        with patch("alerts.enabled", return_value=True), patch(
            "alerts.send", side_effect=TimeoutError()
        ) as send:
            self.req("beneficiary", "sos")
            alerts.run(main.db, main.dsn)
            alerts.run(main.db, main.dsn)
            self.assertEqual(send.call_count, 2)
            self.assertTrue(
                all(
                    x["status"] == "unknown"
                    for x in self.req("beneficiary")["delivery"]
                )
            )

    def test_no_gps_before_consent(self):
        self.begin()
        self.req(
            "caregiver",
            "gps",
            422,
            lat=6.5,
            lon=3.4,
            at=time.time(),
            accuracy=22,
            consent=False,
        )
        self.req("beneficiary", "permissions", allow=[])
        self.gps(422)

    def test_reading_pruning(self):
        self.req("beneficiary", "wearable", enabled=True)
        self.req("beneficiary", "observe", reading=dict(oxygen=98, at=time.time()))
        with patch("time.time", return_value=time.time() + 3602):
            self.assertFalse(self.req("sponsor")["readings"])
