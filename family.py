"""Consent-scoped operational timeline. No clinical observations or tracking."""

from common import find, text, date, require, uid
import datetime as dt, os
from zoneinfo import ZoneInfo

CHECKS = {
    "identity": "Identity",
    "screen": "Background screening",
    "refs": "References",
    "credential": "Professional credentials",
}


def today():
    return dt.datetime.now(ZoneInfo("Africa/Lagos")).date()


def primary_verified(v, t):
    c = v.get("carer", {})
    return bool(
        v["state"] == "Verified"
        and c.get("approved")
        and c["expires"] >= str(t)
        and all(c.get("evidence", {}).get(k) for k in CHECKS)
    )


def active(v, t):
    c = v.get("carer", {})
    screening = c.get("screening", {})
    return bool(
        primary_verified(v, t)
        and c.get("valid_until", "9999") >= str(t)
        and (
            (not screening and os.getenv("MODE") != "deployed")
            or (screening.get("state") == "Cleared" and screening["until"] >= str(t))
        )
    )


def linked(s, r):
    b = r.get("booking") or {}
    return next((v for v in s["providers"] if v["name"] == b.get("provider")), None)


def assigned(s, r, t):
    v = linked(s, r)
    return bool(v and active(v, t) and v["carer"]["id"] == r["booking"].get("carer"))


def vet(s, a, p, t):
    v = find(s["providers"], p)
    if a == "suspend":
        require(v.get("carer"))
        v["carer"].update(approved=False, reason=text(p, "reason"))
        return
    require(v["state"] == "Verified", "Verify the provider organization first")
    expiry = date(p, "expires")
    require(
        t <= expiry <= t + dt.timedelta(days=366),
        "Review within one year and before any evidence expires",
    )
    require(p.get("attest") == "Passed", "Record completed checks only")
    proof = {k: text(p, k) for k in CHECKS}
    require(
        len(set(proof.values())) == 4,
        "Use a distinct supporting reference for each check",
    )
    if v.get("carer"):
        v.setdefault("prior", []).append(v["carer"])
    v["carer"] = dict(
        id=uid(),
        name=text(p, "display"),
        job=text(p, "job"),
        reviewed=str(t),
        expires=str(expiry),
        approved=True,
        evidence=proof,
    )


def log(r, label, source):
    r.setdefault("feed", []).append(
        dict(
            label=label,
            source=source,
            at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        )
    )


def act(s, a, p, t):
    r = find(s["items"], p)
    if a == "unshare":
        r.get("care", {}).pop("grants", None)
        r.pop("sharing", None)
        return
    require(
        r.get("consent") and r["state"] == "Active" and r["renew"] > str(t),
        "Active consent and membership required",
    )
    if a == "share":
        until = date(p, "until")
        require(
            t <= until <= t + dt.timedelta(days=90),
            "Select a sharing end date within 90 days",
        )
        require(
            p.get("allow") == "Allow" and p.get("sponsor") == r["sponsor"],
            "Confirm the assigned sponsor alias",
        )
        r["sharing"] = dict(
            until=str(until), start=len(r.get("feed", [])), sponsor=r["sponsor"]
        )
        log(r, "Sharing enabled", "Beneficiary")
    elif a == "pulse":
        label = text(p, "update")
        require(
            label in ("Checked in", "Please call me", "Request coordinator follow-up")
        )
        log(r, label, "Beneficiary")
    elif a == "reassign":
        v = linked(s, r)
        require(v and active(v, t) and not assigned(s, r, t))
        r["booking"].pop("evv", None)
        r["booking"]["carer"] = v["carer"]["id"]
        r["booking"].pop("progress", None)
        log(r, "New caregiver assigned", "Coordinator")
    elif a == "progress":
        require(assigned(s, r, t), "No currently vetted caregiver for this visit")
        b = r["booking"]
        require(
            b.get("date") == str(t), "Check in on the scheduled visit date in Nigeria"
        )
        stage = text(p, "stage")
        flow = {
            "": ["On the way", "Arrived", "Unable to reach family"],
            "On the way": ["Arrived", "Unable to reach family"],
            "Arrived": ["Visit underway", "Visit ended"],
            "Visit underway": ["Visit ended"],
            "Unable to reach family": ["Arrived"],
        }
        require(
            stage in flow.get(b.get("progress", ""), []),
            "Check the previous visit status",
        )
        b["progress"] = stage
        log(r, stage, "Caregiver")
    else:
        raise ValueError("Unknown family action")


def project(s, r, t):
    share = r.get("sharing")
    if not (
        share
        and r.get("consent")
        and r["state"] == "Active"
        and r["renew"] > str(t)
        and share["until"] >= str(t)
        and share["sponsor"] == r["sponsor"]
    ):
        return {"shared": False}
    v = linked(s, r)
    b = r.get("booking") or {}
    out = dict(
        shared=True,
        until=share["until"],
        date=b.get("date"),
        events=list(reversed(r.get("feed", [])[share["start"] :]))[:30],
        hasVisit=bool(b),
        caregiver=None,
    )
    if assigned(s, r, t):
        c = v["carer"]
        out["caregiver"] = dict(
            name=c["name"],
            role=c["job"],
            organization=v["name"],
            reviewed=c["reviewed"],
            expires=min(
                c["expires"],
                c.get("valid_until", "9999"),
                c.get("screening", {}).get("until", "9999"),
            ),
            checks=list(CHECKS.values()),
        )
    return out
