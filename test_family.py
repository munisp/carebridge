from test_app import main, d
import family, portal, unittest, datetime as dt
from flask import g
from werkzeug.exceptions import Forbidden


class Family(unittest.TestCase):
    def setUp(self):
        self.t = main.today()
        self.s = d.seed(self.t)
        self.r = self.s["items"][0]
        self.v = self.s["providers"][0]

    def act(self, a, **p):
        d.apply(self.s, a, dict(id=self.r["id"], **p), self.t)

    def feed(self):
        return family.project(self.s, self.r, self.t)

    def test_private_evidence(self):
        self.assertEqual(len(self.feed()["caregiver"]["checks"]), 4)
        self.assertNotIn("TEST-", str(self.feed()))
        self.assertNotIn("receipt", str(self.feed()))

    def test_revocation(self):
        self.act("pulse", update="Please call me")
        self.act("unshare")
        self.assertEqual(self.feed(), dict(shared=False))
        self.act("share", sponsor=self.r["sponsor"], until=str(self.t), allow="Allow")
        self.assertNotIn("Please call me", str(self.feed()))
        self.t += dt.timedelta(days=1)
        self.assertFalse(self.feed()["shared"])

    def test_expired(self):
        self.v["carer"]["expires"] = str(self.t - dt.timedelta(days=1))
        self.assertIsNone(self.feed()["caregiver"])
        with self.assertRaises(ValueError):
            self.act("confirm", date=str(self.t), confirmation="c")

    def test_suspension(self):
        self.act("confirm", date=str(self.t), confirmation="c")
        d.apply(
            self.s, "suspend", dict(id=self.v["id"], reason="manual review"), self.t
        )
        with self.assertRaises(ValueError):
            self.act("progress", stage="Arrived")
        self.assertIsNone(self.feed()["caregiver"])

    def test_flow(self):
        self.act("confirm", date=str(self.t), confirmation="c")
        with self.assertRaises(ValueError):
            self.act("progress", stage="Visit ended")
        for stage in ["Arrived", "Visit underway", "Visit ended"]:
            self.act("progress", stage=stage)
        self.assertEqual(self.feed()["events"][0]["label"], "Visit ended")

    def test_roles(self):
        with main.app.test_request_context("/"):
            g.assignment = self.v["carer"]["id"]
            portal.permit(self.s, ["caregiver"], "progress", {"id": self.r["id"]})
            with self.assertRaises(Forbidden):
                portal.permit(
                    self.s, ["caregiver"], "progress", {"id": self.s["items"][1]["id"]}
                )
            g.assignment = self.r["id"]
            with self.assertRaises(Forbidden):
                portal.permit(self.s, ["sponsor"], "share", {"id": self.r["id"]})

    def test_evidence(self):
        with self.assertRaises(ValueError):
            family.vet(
                self.s,
                "vet",
                dict(
                    id=self.v["id"],
                    expires=str(self.t),
                    attest="Passed",
                    identity="A",
                    refs="A",
                    screen="A",
                    credential="A",
                ),
                self.t,
            )
