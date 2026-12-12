"""External identities are bound to a server-issued assignment."""

from flask import abort, g
import family

external = {"beneficiary", "sponsor", "provider", "caregiver"}


def role(roles):
    matched = set(roles) & external
    if len(matched) != 1:
        abort(403)
    return matched.pop()


def scope(s, roles):
    who = role(roles)
    subject = g.assignment
    if who in ("provider", "caregiver"):
        t = family.today()
        v = next(
            (
                x
                for x in s["providers"]
                if (x["id"] if who == "provider" else x.get("carer", {}).get("id"))
                == subject
                and family.active(x, t)
            ),
            None,
        )
        if not v:
            abort(403)
        return [
            r
            for r in s["items"]
            if r.get("consent")
            and r["state"] == "Active"
            and r["renew"] > str(t)
            and family.linked(s, r) == v
            and family.assigned(s, r, t)
        ]
    return [r for r in s["items"] if r["id"] == subject]


def permit(s, roles, a, p):
    who = role(roles)
    if (
        a
        not in {
            "beneficiary": [
                "consent",
                "request",
                "cancel",
                "share",
                "unshare",
                "pulse",
            ],
            "provider": ["confirm"],
            "caregiver": ["progress"],
            "sponsor": [],
        }[who]
    ):
        abort(403)
    if not any(x["id"] == p.get("id") for x in scope(s, roles)):
        abort(403)


def view(s, roles):
    who = role(roles)
    rows = []
    for r in scope(s, roles):
        b = r["booking"] or {}
        feed = None
        if who == "sponsor":
            a = []
            feed = family.project(s, r, family.today())
            detail = (
                "Beneficiary-authorized visit and check-in updates."
                if feed["shared"]
                else "Private • no visit updates shared."
            )
            status = (
                "Membership ended"
                if r["state"] == "Cancelled"
                else "Active" if r["state"] == "Active" else "Awaiting activation"
            )
        elif who == "beneficiary":
            status = r["state"]
            a = (
                ["consent"]
                if status == "Consent needed"
                else ["request"] if status == "Active" and not b else []
            )
            if status == "Active":
                a += [
                    "pulse",
                    (
                        "unshare"
                        if family.project(s, r, family.today())["shared"]
                        else "share"
                    ),
                ]
            if status != "Cancelled":
                a.append("cancel")
            detail = (
                "Assigned sponsor: "
                + r["sponsor"]
                + ". Sharing is optional. Your sponsor can see visit dates, check-ins and caregiver review status during sharing. Stop sharing without cancelling your membership."
            )
            if b:
                detail += (
                    "\n"
                    + b["provider"]
                    + " • "
                    + b["service"]
                    + " • "
                    + b.get("date", "Requested")
                )
            if r.get("sharing"):
                detail += "\nSharing through " + r["sharing"]["until"]
        else:
            a = (
                ([] if b.get("date") else ["confirm"])
                if who == "provider"
                else (["progress"] if b.get("date") else [])
            )
            status = b.get("progress", "Booked" if b.get("date") else "Requested")
            detail = b["service"] + " • " + b.get("date", "Awaiting booking")
        rows.append(
            dict(
                id=r["id"],
                title="Reference " + r["id"],
                subtitle=who,
                status=status,
                value="",
                meta=r["plan"] if who in ("beneficiary", "sponsor") else "",
                actions=a,
                detail=detail,
                report="Contact the coordinator for assistance.",
                family=feed,
            )
        )
    return dict(rows=rows, metrics=[["Assigned records", len(rows)]], portal=who)
