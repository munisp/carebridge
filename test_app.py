import unittest, tempfile, os, datetime as dt

folder = tempfile.TemporaryDirectory()
os.environ["DB"] = folder.name + "/test.db"
for k in [
    "MODEL_PROTOCOL",
    "FAMILY_ALERTS",
    "ICE_SERVERS",
    "REVIEWED_RULES",
    "OPS_WEBHOOK",
    "OPS_SIGNING_KEY",
    "SAM_API_KEY",
    "DATABASE_URL",
    "MODE",
    "OIDC_ISSUER",
    "STRIPE_KEY",
    "STRIPE_WEBHOOK",
    "MODEL_URL",
    "REQUIRE_PAYMENT",
    "KAFKA",
]:
    os.environ.pop(k, None)
import main, domain as d
from integrations import payment_intent


class API(unittest.TestCase):
    def test_dashboard(self):
        c = main.app.test_client()
        with c.get("/") as response:
            self.assertEqual(response.status_code, 200)
        self.assertTrue(c.get("/api").json["rows"])
        self.assertEqual(c.post("/api", json={}).status_code, 400)

    def test_isolation_revision_duplicate(self):
        a, _ = main.change("aa", "me")
        b, _ = main.change("bb", "me")
        self.assertNotEqual(a["items"][0]["id"], b["items"][0]["id"])
        action, p = sample()
        _, n = main.change("aa", "me", action, p, 0, "x")
        self.assertEqual(main.change("aa", "me", action, p, 0, "x")[1], n)
        with self.assertRaises(ValueError):
            main.change("aa", "me", action, p, 0, "y")

    def test_payment_format(self):
        self.assertEqual(payment_intent("a", {}, {}, 101)["amount"], "1.01")
        with self.assertRaises(ValueError):
            payment_intent("b", {}, {}, -1)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.t = dt.date(2026, 1, 1)
        self.s = d.seed(self.t)
        self.r = self.s["items"][0]

    def act(self, a, **p):
        d.apply(self.s, a, {"id": self.r["id"], **p}, self.t)

    def test_cycle(self):
        self.act("confirm", date=str(self.t), confirmation="A")
        self.act("complete", receipt="x")
        self.assertEqual(len(self.r["visits"]), 1)
        self.act("refund", ref="new")
        with self.assertRaises(ValueError):
            self.act("refund", ref="other")

    def test_consent(self):
        self.r = self.s["items"][2]
        with self.assertRaises(ValueError):
            self.act("settle", ref="fake")
        self.act("consent", proof="yes")
        with self.assertRaises(ValueError):
            self.act("settle", ref="DEMO0")
        self.act("settle", ref="good")
        self.act("cancel", reason="stop")
        with self.assertRaises(ValueError):
            self.act("request", service="appointment")

    def test_expiry(self):
        d.tick(self.s, self.t + dt.timedelta(days=30))
        self.assertEqual(self.r["state"], "Renewal due")

    def test_allowance(self):
        self.r = self.s["items"][1]
        self.r["used"] = 2
        with self.assertRaises(ValueError):
            self.act("request", service="Visit")


def sample():
    return "new", dict(name="a", sponsor="s", city="Lagos", plan="Premium")
