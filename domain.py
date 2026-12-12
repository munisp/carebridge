from common import *
import family

slug = "carebridge-africa"
admin = [
    "vet",
    "suspend",
    "reassign",
    "verify",
    "settle",
    "complete",
    "refund",
    "consent",
]
fees = {
    "Essential": 2900,
    "Standard": 5900,
    "Premium": 9900,
    "Executive": 19900,
    "Gold": 19900,
    "Platinum": 39900,
    "Concierge": 79900,
    "PremiumQuarterly": 28500,
    "PremiumHalfYear": 55000,
    "PremiumAnnual": 99900,
}
terms = {"PremiumQuarterly": 90, "PremiumHalfYear": 180, "PremiumAnnual": 365}


def blank():
    return dict(items=[], providers=[], ledger=[])


def seed(t):
    s = blank()
    for i, (name, city, plan) in enumerate(
        [
            ("Family 103", "Lagos", "Premium"),
            ("Family 104", "Abuja", "Standard"),
            ("Family 105", "Lagos", "Essential"),
        ]
    ):
        apply(s, "provider", dict(name="Demo Clinic " + str(i), city=city), t)
        apply(
            s, "verify", dict(id=s["providers"][-1]["id"], proof="Synthetic check"), t
        )
        family.vet(
            s,
            "vet",
            dict(
                id=s["providers"][-1]["id"],
                display="Demo caregiver " + str(i + 1),
                job="Visit coordinator",
                identity="TEST-ID",
                screen="TEST-SCREEN",
                refs="TEST-REFS",
                credential="TEST-ROLE",
                expires=str(t + dt.timedelta(days=180)),
                attest="Passed",
            ),
            t,
        )
        apply(
            s,
            "new",
            dict(name=name, city=city, plan=plan, sponsor="Sponsor " + str(i)),
            t,
        )
        p = dict(
            id=s["items"][-1]["id"],
            proof="Synthetic consent",
            ref="DEMO" + str(i),
            service="Visit coordination",
        )
        if i != 2:
            apply(s, "consent", p, t)
            apply(s, "settle", p, t)
        if not i:
            apply(s, "request", p, t)
    family.act(
        s,
        "share",
        dict(
            id=s["items"][0]["id"],
            sponsor="Sponsor 0",
            allow="Allow",
            until=str(t + dt.timedelta(days=14)),
        ),
        t,
    )
    family.act(s, "pulse", dict(id=s["items"][0]["id"], update="Checked in"), t)
    return s


allowances = {
    "Essential": 1,
    "Standard": 2,
    "Premium": 4,
    "Executive": 8,
    "Gold": 8,
    "Platinum": 16,
    "Concierge": 32,
    "PremiumQuarterly": 12,
    "PremiumHalfYear": 24,
    "PremiumAnnual": 48,
}


def prompt(r, t):
    if r["state"] == "Renewal due":
        return "Hold service • request renewal review"
    if r["state"] != "Active":
        return ""
    b = r["booking"]
    if b and "date" not in b and b["requested"] < str(t):
        return "Escalate unanswered booking to coordinator"
    if b and b.get("date", "9999") <= str(t):
        return "Confirm attendance with beneficiary"
    if r["renew"] <= str(t + dt.timedelta(days=3)):
        return "Prepare renewal reminder • verify permission"
    return ""


def tick(s, t):
    changed = False
    for r in s["items"]:
        if r["state"] == "Active" and r["renew"] <= str(t):
            if r["booking"]:
                r.setdefault("exceptions", []).append(
                    "Reconcile expired booking "
                    + r["booking"].get("date", "unscheduled")
                )
            r["state"] = "Renewal due"
            r["booking"] = None
            changed = True
    return changed


def apply(s, a, p, t):
    tick(s, t)
    if a in ["vet", "suspend"]:
        return family.vet(s, a, p, t)
    if a in ["share", "unshare", "progress", "pulse", "reassign"]:
        return family.act(s, a, p, t)
    if a in ["new", "provider"]:
        x = dict(id=uid(), name=text(p, "name"), city=text(p, "city"))
        rows = s["items" if a == "new" else "providers"]
        require(not any(r["name"] == x["name"] for r in rows), "Duplicate reference")
        if a == "new":
            require(p["plan"] in fees)
            x.update(
                sponsor=text(p, "sponsor"),
                plan=p["plan"],
                state="Consent needed",
                booking=None,
                visits=[],
                renew="",
            )
        else:
            x.update(state="Unverified")
        rows.append(x)
        return
    if a == "verify":
        x = find(s["providers"], p)
        x.update(proof=text(p, "proof"), state="Verified")
        return
    r = find(s["items"], p)
    state = r["state"]
    b = r["booking"]
    if a == "consent" and state == "Consent needed":
        r.update(consent=text(p, "proof"), state="Payment due")
    elif a == "settle" and state in ["Payment due", "Renewal due"]:
        ref = text(p, "ref")
        require(
            not any(i["ref"] == ref for i in s["ledger"]), "Reference already posted"
        )
        s["ledger"].append(
            dict(id=r["id"], ref=ref, amount=fees[r["plan"]], day=str(t))
        )
        r.update(
            state="Active",
            used=0,
            renew=str(t + dt.timedelta(days=terms.get(r["plan"], 30))),
            last=ref,
        )
    elif a == "refund" and r.get("last"):
        ref = text(p, "ref")
        require(not any(i["ref"] == ref for i in s["ledger"]), "Duplicate reference")
        s["ledger"].append(
            dict(
                id=r["id"],
                ref=ref,
                amount=-fees[r["plan"]],
                day=str(t),
                reversal=r.pop("last"),
            )
        )
        r.update(state="Cancelled", booking=None)
    elif a == "request" and state == "Active" and not b:
        require(
            r.get("used", 0) < allowances[r["plan"]], "Period request allowance reached"
        )
        matches = [
            v for v in s["providers"] if v["city"] == r["city"] and family.active(v, t)
        ]
        require(matches, "No verified provider in this city. Escalate to operations.")
        v = min(
            matches,
            key=lambda v: sum(
                (i["booking"] or {}).get("provider") == v["name"] for i in s["items"]
            ),
        )
        r["used"] = r.get("used", 0) + 1
        r.pop("slots", None)
        r["booking"] = dict(
            carer=v["carer"]["id"],
            provider=v["name"],
            service=text(p, "service"),
            requested=str(t),
        )
    elif a == "confirm" and state == "Active" and b and "date" not in b:
        require(family.assigned(s, r, t), "Reassign a vetted caregiver first")
        day = date(p, "date")
        require(
            str(day) <= family.linked(s, r)["carer"]["expires"],
            "Credentials expire before the visit",
        )
        require(
            t <= day < dt.date.fromisoformat(r["renew"]),
            "Choose a date inside this paid period",
        )
        family.log(r, "Appointment confirmed", "Provider")
        b.update(date=str(day), confirmation=text(p, "confirmation"))
    elif (
        a == "complete" and state == "Active" and b and b.get("date", "9999") <= str(t)
    ):
        require(family.assigned(s, r, t), "Caregiver review required")
        family.log(r, "Completion verified", "Coordinator")
        b.update(receipt=text(p, "receipt"))
        r["visits"].append(b)
        r["booking"] = None
    elif a == "cancel" and state != "Cancelled":
        r.update(state="Cancelled", booking=None, withdrawal=text(p, "reason"))
        r.pop("consent", None)
        r.pop("sharing", None)
        r.get("care", {}).pop("grants", None)
    else:
        raise ValueError("Check consent, payment, visit date and membership status")


def visit_text(b):
    return " • ".join(
        str(b[k])
        for k in (
            "service",
            "provider",
            "requested",
            "date",
            "slot",
            "progress",
            "confirmation",
            "receipt",
        )
        if k in b
    )


def view(s, t):
    rows = []
    active = [r for r in s["items"] if r["state"] == "Active"]
    for r in s["items"]:
        b = r["booking"]
        state = r["state"]
        actions = {
            "Consent needed": ["consent"],
            "Payment due": ["settle"],
            "Renewal due": ["settle"],
            "Cancelled": [],
            "Active": [
                "complete" if b and "date" in b else "confirm" if b else "request"
            ],
        }[state]
        if state != "Cancelled":
            actions += ["cancel"]
        if r.get("last"):
            actions += ["refund"]
        status = ("Scheduled" if "date" in b else "Matching") if b else state
        info = visit_text(b) if b else "No open request"
        report = (
            "Coordination log • "
            + r["name"]
            + "\n"
            + info
            + "\n"
            + "\n".join(visit_text(v) for v in r["visits"])
            + "\nMembership entries (USD, simulated)\n"
            + "\n".join(
                i["day"] + "  " + i["ref"] + "  " + money(i["amount"])
                for i in s["ledger"]
                if i["id"] == r["id"]
            )
        )
        rows.append(
            dict(
                id=r["id"],
                title=r["name"],
                subtitle=r["sponsor"] + " · " + r["city"],
                value="Included" if r.get("parent") else money(fees[r["plan"]]),
                meta=r["plan"],
                status=status,
                actions=actions,
                urgent=bool(prompt(r, t)),
                detail=prompt(r, t)
                + "\n"
                + info
                + f"\nRequests used {r.get('used',0)}/{allowances[r['plan']]}"
                + "\n".join(r.get("exceptions", []))
                + "\nPeriod ends "
                + (r["renew"] or "after activation")
                + " · Coordination only. No clinical advice or insurance.",
                report=report,
            )
        )
    for v in s["providers"]:
        rows.append(
            dict(
                id=v["id"],
                title=v["name"],
                subtitle="Provider directory",
                value=v["city"],
                meta="Network",
                status=v["state"],
                actions=["verify"] if v["state"] == "Unverified" else [],
                detail=v.get("proof", "Check registration and service agreement."),
                report="Provider • " + v["name"],
            )
        )
    values = [fees[r["plan"]] for r in active if not r.get("parent")]
    return dict(
        metrics=[
            ["Active families", len(active)],
            ["Term fees", money(engine(values, sum(values)))],
            ["Open visits", sum(bool(r["booking"]) for r in active)],
            ["Net posted", money(sum(i["amount"] for i in s["ledger"]))],
        ],
        rows=rows,
    )


def sync_household(s):
    for r in s["items"]:
        if not r.get("parent") or r["state"] == "Cancelled":
            continue
        primary = find(s["items"], dict(id=r["parent"]))
        if primary["state"] != "Active":
            r.update(state="Renewal due", booking=None)
            r.pop("sharing", None)
            r.get("care", {}).pop("grants", None)
            if primary["state"] == "Cancelled":
                r.pop("parent")
        elif r["renew"] != primary["renew"] or r["state"] != "Active":
            r.update(renew=primary["renew"], state="Active", used=0)
