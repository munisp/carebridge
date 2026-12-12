"""Care operations use the membership transaction and audit stream."""

from common import uid, require, text, cents, date, money
import calendar, datetime as dt
from flask import abort, g
import domain, family, portal, exchange

weights = dict(
    completion=20,
    medication=15,
    patient=15,
    family=10,
    attendance=10,
    supervision=15,
    training=5,
    reporting=5,
    communication=5,
)
areas = "physical medication nutrition mobility cognition emotional social hygiene falls chronic family emergency"
rates = dict(Independent=400, Assisted=700, Premium=1000, Skilled=1500, Luxury=2500)
forms = {}


def form(group, key, roles, fields="", **choices):
    forms[key] = dict(
        group=group, roles=roles.split(), fields=fields.split(), choices=choices
    )


form("Family", "cover", "admin", "dependent authorization")
form(
    "Clinical",
    "allow_exchange",
    "beneficiary",
    "permission expires_date",
    permission=["Import", "Import and export"],
)
form("Clinical", "stop_exchange", "beneficiary")
form("Clinical", "link_ehr", "admin", "ehr evidence")
form("Clinical", "composition", "provider", "composition")
form(
    "Clinical",
    "order",
    "provider",
    "medicine directions start_date stop_date signed_order",
)
form("Clinical", "stop_order", "provider", "order reason")
form(
    "Living",
    "medication_record",
    "facility caregiver",
    "order scheduled_time result witness note",
    result=["Given", "Declined", "Held", "Missed"],
)
form(
    "Family",
    "verify_payment",
    "sponsor admin",
    "invoice processor",
    processor=["Paystack", "Flutterwave"],
)
form("Family", "share_updates", "beneficiary", "payer expires_date")
form("Family", "revoke_updates", "beneficiary", "payer")
form(
    "Visits",
    "audit",
    "admin",
    "visit finding follow_up",
    finding=["Pass", "Corrective action"],
)
form("Clinical", "link", "admin", "patient evidence")
form("Clinical", "document", "provider", "FHIR_JSON")
form("Clinical", "import", "provider", "resource", resource=exchange.types)
form("Clinical", "export", "provider", "record")
form("Clinical", "plan", "provider", areas)
form(
    "Clinical",
    "note",
    "provider",
    "category note",
    category=[
        "Nurse review",
        "Consultation",
        "Referral",
        "Lab review",
        "Paper chart transcription",
        "Follow-up",
        "Medication review",
    ],
)
form(
    "Visits",
    "certify",
    "admin",
    "provider references background_date first_aid_date privacy_date competency_date safeguarding_date audit_date performance_date evidence",
)
form("Visits", "arrive", "caregiver", "latitude longitude identity_reference")
form("Visits", "finish", "caregiver", "tasks exceptions evidence")
form(
    "Visits",
    "confirm_visit",
    "beneficiary",
    "decision comment",
    decision=["Accept", "Dispute"],
)
form("Visits", "authorize", "admin", "review amount_USD")
form("Visits", "message", "caregiver beneficiary provider", "message")
form(
    "Quality",
    "incident",
    "beneficiary sponsor caregiver provider facility admin",
    "severity report",
    severity=["Complaint", "Incident", "Critical"],
)
form("Quality", "acknowledge", "admin", "case owner")
form("Quality", "resolve", "admin", "case investigation correction review")
form("Quality", "score", "admin", "provider " + " ".join(weights))
form("Family", "pledge", "admin", "payer country share_percent")
form(
    "Family",
    "propose",
    "admin",
    "purpose total_USD deposit_USD months agreement",
    months=["0", "3", "6", "12", "24"],
)
form("Family", "vote", "sponsor", "proposal decision", decision=["Yes", "No"])
form("Family", "receipt", "admin", "invoice paid_USD processor_reference evidence")
form(
    "Living",
    "register",
    "admin",
    "name city model beds tier staffing specialties medical accessibility hospital power water tour inspection inspection_expiry",
    model=["Certified", "Managed", "Owned"],
    tier=list(rates),
)
form("Living", "admit", "admin", "home bed authorization")
form("Living", "transfer", "admin", "home bed authorization")
form("Living", "discharge", "admin facility", "handoff")
form(
    "Living",
    "round",
    "facility",
    "category note",
    category=[
        "Round",
        "Meal",
        "Activity",
        "Family update",
    ],
)
form("Living", "shift", "facility", "home staff start end")
form("Living", "inventory", "facility", "home item quantity reorder")
form("Living", "purchase", "admin", "home item quantity cost_USD evidence")
form("Living", "rent", "facility admin", "period")
form("Living", "review", "beneficiary", "stars comment", stars=list("12345"))
form("Living", "inspect", "admin", "home inspection inspection_expiry")
import automation

forms.update(automation.forms)
global_actions = {
    "register",
    "inspect",
    "shift",
    "inventory",
    "purchase",
    "certify",
    "score",
}


def month(t, n):
    y, m = divmod(t.year * 12 + t.month - 1 + n, 12)
    return dt.date(y, m + 1, min(t.day, calendar.monthrange(y, m + 1)[1]))


def number(p, k, low, high):
    n = int(p[k])
    require(low <= n <= high, k + " outside permitted range")
    return n


def lookup(rows, key):
    x = next((r for r in rows if r["id"] == key), None)
    require(x, "Select a valid record")
    return x


def assigned_home(r):
    return r.get("care", {}).get("residence", {}).get("home")


def role(roles, demo):
    if demo:
        return "demo"
    if set(roles) & portal.external:
        return portal.role(roles)
    if "admin" in roles:
        return "admin"
    abort(403)


def scope(s, who, actor):
    if who in ("admin", "demo"):
        return s["items"]
    if who == "facility":
        return [
            r
            for r in s["items"]
            if assigned_home(r) == g.assignment and r.get("consent")
        ]
    if who == "sponsor":
        return [
            r
            for r in s["items"]
            if r["id"] == g.assignment
            or any(x["payer"] == actor for x in r.get("care", {}).get("pledges", []))
        ]
    return portal.scope(s, [who])


def allowed(who):
    return {k: v for k, v in forms.items() if who == "demo" or who in v["roles"]}


def invoice(c, payer, amount, due, ref):
    if amount:
        c.setdefault("invoices", []).append(
            dict(
                id=uid(),
                payer=payer,
                due=str(due),
                amount=amount,
                ref=ref,
                status="Due",
            )
        )


def allocate(c, prop, t):
    shares = c["pledges"]
    n = int(prop["months"])
    total = prop["total"]
    down = prop["deposit"] if n else total
    schedule = [down] + [
        (total - down) // n + (i < (total - down) % n) for i in range(n)
    ]
    for i, due in enumerate(schedule):
        cumulative = previous = 0
        for x in shares:
            cumulative += x["share"]
            part = due * cumulative // 100
            invoice(c, x["payer"], part - previous, month(t, i), prop["id"])
            previous = part
    prop["status"] = "Invoiced"


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def apply(s, a, data, t, tenant, actor, who):
    if a not in allowed(who):
        abort(403)
    f = forms[a]
    p = {k: text(data, k, 65000 if k == "FHIR_JSON" else 700) for k in f["fields"]}
    for k, opts in f["choices"].items():
        require(p[k] in opts, "Invalid " + k)
    homes = s.setdefault("homes", [])
    if a not in global_actions:
        r = lookup(scope(s, who, actor), data["id"])
        c = r.setdefault("care", {})
        if a not in (
            "stop_exchange",
            "revoke_updates",
            "verify_payment",
            "incident",
            "acknowledge",
            "resolve",
            "receipt",
            "discharge",
            "transfer",
            "rent",
            "confirm_visit",
            "authorize",
        ):
            require(
                r.get("consent") and r["state"] == "Active" and r["renew"] > str(t),
                "Active membership and consent required",
            )
        b = r.get("booking") or {}
        if who == "facility" and assigned_home(r) != g.assignment:
            abort(403)
    if a == "allow_exchange":
        require(
            t <= date(p, "expires_date") <= t + dt.timedelta(days=90),
            "Choose an expiry within 90 days",
        )
        c["exchange"] = dict(**p, at=now(), actor=actor)
        return
    if a == "stop_exchange":
        c.pop("exchange", None)
        return
    if a in ("import", "export", "composition"):
        grant = c.get("exchange", {})
        require(
            grant.get("expires_date", "") >= str(t)
            and (a != "export" or grant.get("permission") == "Import and export"),
            "Beneficiary exchange permission required",
        )
    if a in ("certify", "score"):
        v = lookup(s["providers"], p["provider"])
        carer = v["carer"]
        if a == "certify":
            refs = [x.strip() for x in p["references"].split(",") if x.strip()]
            require(len(set(refs)) >= 3, "Three distinct reference IDs required")
            dates = [dt.date.fromisoformat(carer["expires"])]
            for k, n in zip(f["fields"][2:-1], [12, 12, 12, 6, 6, 3, 1]):
                day = date(p, k)
                require(day <= t < month(day, n), "Expired or future check " + k)
                dates.append(month(day, n) - dt.timedelta(days=1))
            require(
                family.primary_verified(v, t),
                "Complete primary vetting first",
            )
            carer.update(controls=p, valid_until=str(min(dates)))
        else:
            points = sum(number(p, k, 0, 100) * w for k, w in weights.items()) / 100
            band = next(
                label
                for floor, label in [
                    (95, "Platinum"),
                    (90, "Gold"),
                    (85, "Silver"),
                    (75, "Improvement"),
                    (0, "Supervisor review"),
                ]
                if points >= floor
            )
            carer.setdefault("scores", []).append(
                dict(day=str(t), inputs=p, points=points, band=band)
            )
            if points < 75:
                carer["approved"] = False
    elif a == "cover":
        child = lookup(s["items"], p["dependent"])
        capacity = {"Gold": 2, "Executive": 2, "Platinum": 2, "Concierge": 4}.get(
            r["plan"], 1
        )
        require(
            not r.get("parent")
            and sum(
                x.get("parent") == r["id"] and x["state"] != "Cancelled"
                for x in s["items"]
            )
            < capacity - 1,
            "No household seats available",
        )
        require(
            child["state"] == "Payment due"
            and child.get("consent")
            and child["sponsor"] == r["sponsor"]
            and not child.get("parent"),
            "Select an unpaid, consenting household member with matching sponsor",
        )
        child.update(
            parent=r["id"],
            household_proof=p["authorization"],
            plan=r["plan"],
            renew=r["renew"],
            used=0,
            state="Active",
        )
    elif a == "audit":
        visit = next((x for x in r["visits"] if x["receipt"] == p["visit"]), None)
        require(visit and not visit.get("audit"), "Choose an unaudited visit receipt")
        visit["audit"] = dict(**p, by=actor, at=now())
        if p["finding"] != "Pass":
            apply(
                s,
                "incident",
                dict(id=r["id"], severity="Incident", report=p["follow_up"]),
                t,
                tenant,
                actor,
                who,
            )
    elif a == "link_ehr":
        import uuid

        require(
            str(uuid.UUID(p["ehr"])) == p["ehr"]
            and all(x.get("care", {}).get("ehr") != p["ehr"] for x in s["items"])
            and not c.get("ehr"),
            "Unique EHR UUID required",
        )
        c.update(ehr=p["ehr"], ehr_authorization=p["evidence"])
    elif a == "composition":
        exchange.composition(c, p, tenant)
    elif a == "order":
        require(
            date(p, "start_date") <= date(p, "stop_date")
            and not any(
                x["signed_order"] == p["signed_order"] for x in c.get("orders", [])
            ),
            "Check dates and signed order reference",
        )
        c.setdefault("orders", []).append(dict(**p, id=uid(), by=actor, at=now()))
    elif a == "stop_order":
        x = lookup(c["orders"], p["order"])
        require(not x.get("stopped"))
        x.update(stopped=now(), reason=p["reason"], stopped_by=actor)
    elif a == "medication_record":
        x = lookup(c["orders"], p["order"])
        require(
            (
                assigned_home(r)
                if who == "facility"
                else (b.get("evv", {}).get("at") and not b["evv"].get("ended"))
            ),
            "No active care encounter",
        )
        when = dt.datetime.fromisoformat(p["scheduled_time"])
        from zoneinfo import ZoneInfo

        day = when.astimezone(ZoneInfo("Africa/Lagos")).date()
        require(
            when.tzinfo
            and day == t
            and not x.get("stopped")
            and x["start_date"] <= str(day) <= x["stop_date"],
            "Use an active order and today's scheduled time with offset",
        )
        p["scheduled_time"] = when.astimezone(dt.timezone.utc).isoformat()
        require(
            not any(
                y["order"] == x["id"] and y["scheduled_time"] == p["scheduled_time"]
                for y in c.get("mar", [])
            ),
            "Already documented",
        )
        c.setdefault("mar", []).append(dict(**p, by=actor, at=now()))
        if p["result"] != "Given":
            apply(
                s,
                "incident",
                dict(
                    id=r["id"],
                    severity="Incident",
                    report="Review administration exception " + p["result"],
                ),
                t,
                tenant,
                actor,
                who,
            )
    elif a in ("share_updates", "revoke_updates"):
        grants = c.setdefault("grants", {})
        if a == "revoke_updates":
            grants.pop(p["payer"], None)
        else:
            require(
                any(x["payer"] == p["payer"] for x in c["pledges"])
                and t <= date(p, "expires_date") <= t + dt.timedelta(days=90),
                "Check sponsor and expiry",
            )
            grants[p["payer"]] = p["expires_date"]
    elif a == "verify_payment":
        bill = lookup(c["invoices"], p["invoice"])
        require(not bill.get("checkout"), "Checkout reserved")
        if who == "sponsor" and not (
            bill["payer"] == actor
            or (g.assignment == r["id"] and bill["ref"].startswith("Rent "))
        ):
            abort(403)
        require(bill["status"] == "Due")
        receipt = exchange.verify(bill, p["processor"], tenant)
        require(
            not any(
                y.get("processor_reference") == receipt
                for m in s["items"]
                for y in m.get("care", {}).get("invoices", [])
            )
        )
        bill.update(
            processor_reference=receipt, status="Reconciled", at=now(), reviewer=actor
        )
    elif a == "link":
        require(
            not c.get("patient") or c["patient"] == p["patient"],
            "Patient already linked",
        )
        require(
            not any(
                x != r and x.get("care", {}).get("patient") == p["patient"]
                for x in s["items"]
            ),
            "Patient already in use",
        )
        c.update(p)
    elif a in ("import", "export", "document"):
        require(c.get("patient"), "Link a patient first")
        if a == "export":
            require(
                not lookup(c["records"], p["record"]).get("pending"),
                "Publication in progress",
            )
        exchange.run(c, a, p, tenant, actor)
    elif a in ("note", "plan", "message", "round"):
        if a == "round":
            require(assigned_home(r), "Admit resident first")
        c.setdefault(a, []).append(dict(**p, at=now(), author=actor))
    elif a == "arrive":
        require(c.get("plan"), "Record a care plan first")
        require(
            -90 <= float(p["latitude"]) <= 90 and -180 <= float(p["longitude"]) <= 180,
            "Invalid location",
        )
        require(
            family.assigned(s, r, t)
            and family.linked(s, r)["carer"].get("valid_until", "") >= str(t),
            "Updated checks required",
        )
        require(not b.get("evv"), "Already checked in")
        if b.get("progress") != "Arrived":
            family.act(s, "progress", dict(id=r["id"], stage="Arrived"), t)
        family.act(s, "progress", dict(id=r["id"], stage="Visit underway"), t)
        b["evv"] = dict(**p, at=now(), worker=actor, carer=b["carer"])
    elif a == "finish":
        ev = b["evv"]
        require(
            ev["worker"] == actor and ev["carer"] == b["carer"] and not ev.get("ended")
        )
        if b.get("progress") != "Visit ended":
            family.act(s, "progress", dict(id=r["id"], stage="Visit ended"), t)
        ev.update(p, ended=now())
    elif a == "confirm_visit":
        ev = b["evv"]
        require(ev.get("ended") and "decision" not in ev)
        ev.update(p)
        if p["decision"] == "Dispute":
            apply(
                s,
                "incident",
                dict(id=r["id"], severity="Complaint", report=p["comment"]),
                t,
                tenant,
                actor,
                who,
            )
    elif a == "authorize":
        ev = b["evv"]
        require(
            ev.get("decision") == "Accept"
            and not any("closed" not in x for x in c.get("cases", [])),
            "Resolve complaints and obtain acceptance first",
        )
        require(who == "demo" or actor != ev["worker"])
        require(
            family.linked(s, r)["carer"]["valid_until"] >= str(t)
            and ev["carer"] == b["carer"]
        )
        ev.update(authorized=cents(p, "amount_USD"), review=p["review"], approver=actor)
        domain.apply(s, "complete", dict(id=r["id"], receipt="QA-" + uid()), t)
    elif a == "incident":
        x = dict(**p, id=uid(), opened=now(), by=actor)
        c.setdefault("cases", []).append(x)
        if p["severity"] == "Critical":
            v = family.linked(s, r)
            if v and b.get("carer") == v["carer"]["id"]:
                v["carer"].update(approved=False, reason="Critical review")
            if assigned_home(r):
                lookup(homes, assigned_home(r))["hold"] = True
    elif a in ("acknowledge", "resolve"):
        x = lookup(c["cases"], p["case"])
        require(not x.get("closed"))
        if a == "acknowledge":
            require(not x.get("ack"))
            x.update(ack=now(), owner=p["owner"])
        else:
            require(x.get("ack") and (who == "demo" or x["by"] != actor))
            x.update(p, closed=now())
            if b.get("evv", {}).get("decision") == "Dispute":
                b["evv"]["dispute"] = b["evv"].pop("comment")
                del b["evv"]["decision"]
    elif a == "pledge":
        shares = c.setdefault("pledges", [])
        n = number(p, "share_percent", 1, 100)
        require(
            sum(x["share"] for x in shares) + n <= 100
            and all(x["payer"] != p["payer"] for x in shares),
            "Check payer and allocation",
        )
        shares.append(dict(payer=p["payer"], country=p["country"], share=n))
    elif a == "propose":
        require(
            sum(x["share"] for x in c.get("pledges", [])) == 100, "Allocate 100% first"
        )
        total = cents(p, "total_USD")
        deposit = cents(p, "deposit_USD") if int(p["months"]) else total
        require(
            not int(p["months"]) or total > deposit, "Deposit must be less than total"
        )
        c.setdefault("proposals", []).append(
            dict(**p, total=total, deposit=deposit, id=uid(), votes={}, status="Voting")
        )
    elif a == "vote":
        x = lookup(c["proposals"], p["proposal"])
        payers = [y["payer"] for y in c["pledges"]]
        payer = data.get("payer") if who == "demo" else actor
        require(
            x["status"] == "Voting" and payer in payers and payer not in x["votes"],
            "One vote per sponsor",
        )
        x["votes"][payer] = p["decision"]
        if p["decision"] == "No":
            x["status"] = "Declined"
        elif len(x["votes"]) == len(payers):
            allocate(c, x, t)
    elif a == "receipt":
        bill = lookup(c["invoices"], p["invoice"])
        require(not bill.get("checkout"), "Checkout reserved")
        require(
            bill["status"] == "Due" and cents(p, "paid_USD") == bill["amount"],
            "Amount mismatch or already paid",
        )
        require(
            not any(
                y.get("processor_reference") == p["processor_reference"]
                for m in s["items"]
                for y in m.get("care", {}).get("invoices", [])
            ),
            "Duplicate reference",
        )
        bill.update(p, status="Reconciled", at=now(), reviewer=actor)
    else:
        living(s, a, p, t, who, None if a in global_actions else r)


def living(s, a, p, t, who, r):
    homes = s["homes"]
    if a in ("register", "inspect"):
        require(date(p, "inspection_expiry") >= t, "Inspection expired")
    if a == "register":
        homes.append(
            dict(
                **p,
                id=uid(),
                capacity=number(p, "beds", 1, 5000),
                monthly=rates[p["tier"]],
                stock={},
                purchases=[],
                reviews=[],
                shifts=[],
            )
        )
        return
    if r:
        c = r["care"]
        current = assigned_home(r)
        c.setdefault("moves", [])
        if a == "discharge":
            require(current)
            c["moves"].append(dict(**p, at=now(), previous=c.pop("residence")))
            return
    h = lookup(homes, p.get("home") or current)
    if who == "facility" and h["id"] != g.assignment:
        abort(403)
    if a == "inspect":
        require(
            not any(
                assigned_home(m) == h["id"]
                and any(
                    x["severity"] == "Critical" and not x.get("closed")
                    for x in m["care"].get("cases", [])
                )
                for m in s["items"]
            )
        )
        h.update(p, hold=False)
    elif a in ("admit", "transfer"):
        require(
            (a == "admit") == (not current) and c.get("plan") and r.get("consent"),
            "Check care plan and admission status",
        )
        require(
            not h.get("hold") and h["inspection_expiry"] >= str(t),
            "Admissions suspended",
        )
        bed = number(p, "bed", 1, h["capacity"])
        require(
            not any(
                assigned_home(m) == h["id"] and m["care"]["residence"]["bed"] == bed
                for m in s["items"]
            ),
            "Bed occupied",
        )
        c["moves"].append(dict(at=now(), previous=c.get("residence"), **p))
        c["residence"] = dict(home=h["id"], bed=bed, since=str(t))
    elif a == "shift":
        start, end = [dt.datetime.fromisoformat(p[k]) for k in ("start", "end")]
        require(
            start.tzinfo and end.tzinfo and start < end,
            "Include a timezone offset and check shift times",
        )
        require(
            not any(
                x["staff"] == p["staff"]
                and start < dt.datetime.fromisoformat(x["end"])
                and end > dt.datetime.fromisoformat(x["start"])
                for y in homes
                for x in y["shifts"]
            ),
            "Overlapping shift",
        )
        h["shifts"].append(p)
    elif a == "inventory":
        require(not h["stock"].get(p["item"], {}).get("pending"), "Purchase pending")
        h["stock"][p["item"]] = dict(
            count=number(p, "quantity", 0, 100000),
            minimum=number(p, "reorder", 0, 100000),
        )
    elif a == "purchase":
        h["stock"][p["item"]]["count"] += number(p, "quantity", 1, 100000)
        h["purchases"].append(dict(**p, at=now(), cost=cents(p, "cost_USD")))
    elif a == "rent":
        due = dt.date.fromisoformat(p["period"] + "-01")
        ref = "Rent " + p["period"]
        require(
            c["residence"]["since"][:7] <= p["period"] <= str(month(t, 1))[:7]
            and not any(x["ref"] == ref for x in c.get("invoices", [])),
            "Check period or duplicate invoice",
        )
        invoice(c, r["sponsor"], h["monthly"] * 100, due, ref)
    elif a == "review":
        h["reviews"].append(
            dict(stars=int(p["stars"]), comment=p["comment"], day=str(t))
        )
    else:
        raise ValueError("Unknown action")


def project(s, who, actor, t):
    rows = []
    staff = who in ("admin", "demo")
    for m in scope(s, who, actor):
        c = m.get("care", {})
        b = m["booking"] or {}
        data = {}
        if staff:
            data = c
        elif who == "sponsor":
            if m["id"] == g.assignment:
                data["updates"] = family.project(s, m, t)
            if (
                c.get("grants", {}).get(actor, "") >= str(t)
                and m.get("consent")
                and m["state"] == "Active"
                and m["renew"] > str(t)
            ):
                data["authorized_summary"] = dict(
                    name=m["name"],
                    next_visit=b.get("date"),
                    progress=b.get("progress"),
                    visits=len(m["visits"]),
                )
            data["invoices"] = [
                {k: x[k] for k in ("id", "ref", "amount", "status", "due")}
                for x in c.get("invoices", [])
                if x["payer"] == actor
                or (m["id"] == g.assignment and x["ref"].startswith("Rent "))
            ]
            if any(x["payer"] == actor for x in c.get("pledges", [])):
                data["proposals"] = [
                    dict(
                        id=x["id"],
                        purpose=x["purpose"],
                        total=x["total"],
                        months=x["months"],
                        deposit=x["deposit"],
                        status=x["status"],
                        decision=x["votes"].get(actor),
                    )
                    for x in c.get("proposals", [])
                ]
        else:
            keys = {
                "facility": "plan residence round orders mar",
                "provider": "patient records plan note message round orders mar compositions exchange governance reading_reviews",
                "beneficiary": "plan note message round residence records orders mar compositions grants exchange governance sync",
                "caregiver": "plan message orders mar",
            }[who]
            data = {k: c[k] for k in keys.split() if k in c}
        if staff:
            data = dict(
                data,
                visit_receipts=[
                    dict(
                        receipt=x["receipt"],
                        date=x["date"],
                        audit=x.get("audit"),
                        transfer=x.get("transfer"),
                        settlement=x.get("settlement"),
                    )
                    for x in m["visits"]
                ],
            )
        if who != "sponsor":
            data = dict(
                data,
                visit={
                    k: b[k]
                    for k in ("provider", "date", "progress", "service")
                    if k in b
                },
            )
            data["visit"].update(
                {
                    k: v
                    for k, v in b.get("evv", {}).items()
                    if k in ("at", "ended", "tasks", "exceptions", "decision")
                }
            )
            data["completed"] = len(m["visits"])
        if who == "caregiver":
            data["authorized_USD"] = money(
                sum(
                    x["evv"]["authorized"]
                    for x in m["visits"]
                    if x.get("evv", {}).get("carer") == g.assignment
                    and "authorized" in x["evv"]
                )
            )
        rows.append(
            dict(
                id=m["id"],
                name=(
                    m["name"]
                    if who != "sponsor" or m["id"] == g.assignment
                    else m["id"]
                ),
                data=data,
            )
        )
    homes = []
    for h in s.get("homes", []):
        if who == "facility" and g.assignment != h["id"]:
            continue
        occupied = sum(assigned_home(m) == h["id"] for m in s["items"])
        home = dict(
            h,
            available=h["capacity"] - occupied,
            open=not h.get("hold") and h["inspection_expiry"] >= str(t),
        )
        if not staff and who != "facility":
            for k in ("stock", "purchases", "shifts", "orders"):
                home.pop(k, None)
        homes.append(home)
    providers = (
        [
            dict(
                id=v["id"],
                name=v["name"],
                verified=family.active(v, t),
                controls_until=v.get("carer", {}).get("valid_until"),
                score=v.get("carer", {}).get("scores", [])[-1:],
            )
            for v in s["providers"]
        ]
        if staff
        else []
    )
    return dict(
        role=who,
        forms=allowed(who),
        members=rows,
        homes=homes,
        providers=providers,
        metrics=metrics(s, t) if staff else {},
    )


def metrics(s, t):
    allvis = [v for m in s["items"] for v in m["visits"]]
    cases = [x for m in s["items"] for x in m.get("care", {}).get("cases", [])]
    active = [v for v in s["providers"] if family.active(v, t)]
    verified = [v for v in active if v["carer"].get("valid_until", "") >= str(t)]
    docs = [x for x in allvis if x.get("evv", {}).get("ended")]
    missed = [
        x for x in s["items"] if (x["booking"] or {}).get("date", "9999") < str(t)
    ]

    def rate(n, d):
        return f"{100*n/d:.1f}%" if d else "—"

    return {
        "Credential coverage": rate(len(verified), len(s["providers"])),
        "Overdue visits": len(missed),
        "Completion": rate(len(allvis), len(allvis) + len(missed)),
        "EVV documentation": rate(len(docs), len(allvis)),
        "Field audits": rate(sum(bool(x.get("audit")) for x in allvis), len(allvis)),
        "Open cases": sum(not x.get("closed") for x in cases),
        "Critical reviews": sum(
            x["severity"] == "Critical" and not x.get("closed") for x in cases
        ),
    }


def tasks(s, t):
    def job(x, k, msg):
        return x["id"], k, dict(next=msg, day=str(t))

    for m in s["items"]:
        c = m.get("care", {})
        if not c:
            continue
        b = m["booking"] or {}
        if m["state"] == "Active":
            if not c.get("plan"):
                yield job(m, "Enrollment", "Arrange a care plan review.")
            if not b.get("date"):
                yield job(m, "Scheduling", "Review appointment availability.")
            if b and not family.assigned(s, m, t):
                yield job(m, "Matching", "Find a verified replacement.")
            if family.project(s, m, t)["shared"]:
                yield job(
                    m,
                    "Family summary",
                    f"Review daily digest. Completed visits {len(m['visits'])}.",
                )
            if m["renew"] <= str(t + dt.timedelta(days=7)):
                yield job(m, "Retention", "Review upcoming renewal.")
            if m.get("pulse") or c.get("records"):
                yield job(m, "Monitoring", "Route observations for clinician review.")
        if len(m["visits"]) > 10 * sum(bool(v.get("audit")) for v in m["visits"]):
            yield job(m, "Quality", "Select a completed visit for independent audit.")
        for x in c.get("cases", []):
            if not x.get("closed"):
                hours = (
                    dt.datetime.now(dt.timezone.utc)
                    - dt.datetime.fromisoformat(x["opened"])
                ).total_seconds() / 3600
                late = hours > 48 or (not x.get("ack") and hours > 2)
                yield job(
                    x,
                    "Quality",
                    (
                        "Escalate immediately."
                        if late or x["severity"] == "Critical"
                        else "Review open incident."
                    ),
                )
        for x in c.get("invoices", []):
            if x["status"] == "Due" and x["due"] <= str(t):
                yield job(
                    x,
                    "Collections",
                    "Review outstanding payment and send approved reminder.",
                )
            if x.get("at", "")[:10] == str(t):
                yield job(
                    x, "Reconciliation", "Match receipt against processor statement."
                )
    for m in s["items"]:
        if m["state"] != "Active":
            continue
        cycle = {
            "Premium": 30,
            "Gold": 14,
            "Executive": 14,
            "Platinum": 7,
            "Concierge": 7,
        }.get("Premium" if m["plan"].startswith("Premium") else m["plan"])
        if cycle:
            recent = [
                x["at"][:10]
                for x in m.get("care", {}).get("note", [])
                if x["category"] == "Nurse review"
            ]
            if not recent or recent[-1] <= str(t - dt.timedelta(days=cycle)):
                yield m["id"], "Nurse review", dict(
                    next=f"Arrange nurse review on the {cycle} day cycle.",
                    cycle=str(t.toordinal() // cycle),
                )
    for h in s.get("homes", []):
        filled = sum(assigned_home(m) == h["id"] for m in s["items"])
        yield job(
            h,
            "Staffing",
            f"Review staffing coverage for {filled} occupied beds and {len(h['shifts'])} scheduled shifts.",
        )
        if any(x["count"] <= x["minimum"] for x in h["stock"].values()):
            yield job(h, "Procurement", "Review low stock and obtain quotes.")
        if h["inspection_expiry"] <= str(t + dt.timedelta(days=30)):
            yield job(h, "Compliance", "Schedule inspection renewal.")
        yield job(
            h,
            "Business review",
            f"Check occupied bed monthly fees of USD {filled*h['monthly']} against collected receipts and expenses.",
        )
