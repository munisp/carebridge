"""State transitions executed under the existing tenant lock."""

import datetime as dt, json, time, math, os, re
from flask import abort, g
import domain, family, exchange, logistics as L, oversight
from common import require, text, uid, date, cents

forms = {}
privileges = {
    "review_plan": "clinical_reviewer",
    "clear": "screening_reviewer",
    "release_transfer": "finance_reviewer",
    "dispatch": "responder",
    "take_call": "responder",
    "close_call": "responder",
}


privileges.update(oversight.EXTRA)


def authorized(action, roles, authenticated=False):
    return (
        not (strict() or authenticated)
        or action not in privileges
        or privileges[action] in roles
    )


def register(group, a, roles, fields="", **options):
    forms[a] = dict(
        group=group, roles=roles.split(), fields=fields.split(), choices=options
    )


for action, fields in oversight.ACTIONS.items():
    register("Oversight", action, "admin", fields)
register("Network", "screen", "admin", "provider candidate_reference consent_reference")
register("Network", "clear", "admin", "provider review")
register(
    "Network",
    "availability",
    "admin",
    "provider service visit_date slot latitude longitude",
    slot=["Morning", "Afternoon", "Evening"],
)
register("Network", "withdraw_slot", "admin", "provider availability")
register(
    "Network",
    "reserve_slot",
    "admin",
    "service earliest_date latest_date latitude longitude radius_km",
)
register(
    "Governance",
    "assessment",
    "provider",
    "risks allergies current_medication functional_status emergency_plan follow_up_date protocol_reference",
)
register("Governance", "sign_plan", "provider", "signature_reference")
register(
    "Governance",
    "review_plan",
    "admin",
    "decision review",
    decision=["Approve", "Return"],
)
register("Governance", "critical_visit", "admin beneficiary", "visit report")
register("Governance", "take_call", "admin", "emergency")
register(
    "Governance",
    "dispatch",
    "admin",
    "emergency service destination_reference authorization",
    service=["Ambulance", "Hospital"],
)
register("Governance", "close_call", "admin", "emergency handoff outcome")
register("Settlement", "checkout", "sponsor admin", "invoice")
register("Settlement", "release_transfer", "admin", "visit invoice destination")
register("Connections", "pair", "beneficiary", "device")
register("Connections", "disconnect", "beneficiary")
register(
    "Connections",
    "start_sync",
    "beneficiary",
    "interval_minutes",
    interval_minutes=["15", "30", "60"],
)
register("Connections", "stop_sync", "beneficiary")
register("Connections", "publish", "provider", "record approval")
register("Connections", "review_reading", "provider", "reading_time review")
register(
    "Business",
    "lead",
    "admin",
    "contact_reference consent_reference name city sponsor plan",
    plan=[x for x in domain.fees if x != "Executive"],
)
register("Business", "convert", "admin", "lead")
register("Business", "decline", "admin", "lead")
register(
    "Business",
    "reminders",
    "beneficiary",
    "preference",
    preference=["Enable", "Disable"],
)
register(
    "Business",
    "approve_purchase",
    "admin",
    "home item quantity cost_USD supplier_reference",
)
register("Business", "receive_purchase", "admin", "order_id delivery_reference")
register("Business", "resume", "admin", "operation")


def lookup(rows, key):
    x = next((x for x in rows if x["id"] == key), None)
    require(x, "Select a valid record")
    return x


def coordinates(p):
    x, y = float(p["latitude"]), float(p["longitude"])
    require(abs(x) <= 90 and abs(y) <= 180, "Invalid coordinates")
    return [x, y]


def distance(a, b):
    x, y, z, w = map(math.radians, a + b)
    return 12742 * math.asin(
        min(
            1,
            math.sqrt(
                math.sin((x - z) / 2) ** 2
                + math.cos(x) * math.cos(z) * math.sin((y - w) / 2) ** 2
            ),
        )
    )


def qualified(v, t):
    car = v.get("carer", {})
    return (
        family.active(v, t)
        and car.get("screening", {}).get("state") == "Cleared"
        and car.get("valid_until", "") >= str(t)
    )


def match(s, r, t):
    b = r.get("booking") or {}
    req = r.get("care", {}).get("request")
    if (
        not req
        or not b
        or b.get("evv")
        or not r.get("consent")
        or r["state"] != "Active"
    ):
        return
    candidates = []
    for v in s["providers"]:
        if v["city"] != r["city"] or not qualified(v, t):
            continue
        car = v["carer"]
        for slot in car.get("slots", []):
            day = slot["visit_date"]
            if (
                slot.get("withdrawn")
                or slot["service"] != req["service"]
                or not max(req["earliest_date"], str(t)) <= day <= req["latest_date"]
                or day >= r["renew"]
                or not qualified(v, dt.date.fromisoformat(day))
            ):
                continue
            taken = any(
                x["id"] != r["id"] and (x["booking"] or {}).get("slot_id") == slot["id"]
                for x in s["items"]
            )
            if taken or slot.get("used"):
                continue
            km = distance(slot["point"], req["point"])
            if km > req["radius"]:
                continue
            if b.get("slot_id") == slot["id"]:
                req.update(state="Reserved", distance_km=round(km, 2))
                return
            load = sum(
                (x["booking"] or {}).get("carer") == car["id"] for x in s["items"]
            )
            score = (car.get("scores") or [{"points": 75}])[-1]["points"]
            candidates.append(
                (
                    (
                        day,
                        ["Morning", "Afternoon", "Evening"].index(slot["slot"]),
                        km + load * 2 - score / 10,
                        slot["id"],
                    ),
                    v,
                    slot,
                    km,
                )
            )
    if not candidates:
        req["state"] = "Needs coverage"
        if b.get("slot_id"):
            for k in ("date", "confirmation", "slot_id", "progress", "slot"):
                b.pop(k, None)
            family.log(r, "Replacement required", "Scheduling")
        return
    _, v, slot, km = min(candidates, key=lambda x: x[0])
    b.pop("progress", None)
    b.update(
        carer=v["carer"]["id"],
        provider=v["name"],
        date=slot["visit_date"],
        slot_id=slot["id"],
        slot=slot["slot"],
        confirmation="Roster-" + slot["id"],
    )
    req.update(state="Reserved", distance_km=round(km, 2))
    family.log(r, "Visit reserved from provider availability", "Scheduling")


def approved(c):
    return c.get("governance", {}).get("state") == "Approved" and c["governance"].get(
        "version"
    ) == len(c.get("plan", []))


def strict():
    return os.getenv("MODE") == "deployed"


def gate(s, a, p, t):
    if a not in ("arrive", "authorize"):
        return
    r = lookup(s["items"], p["id"])
    c = r.get("care", {})
    if strict() or c.get("governance"):
        require(
            approved(c) and c["governance"]["assessment"]["follow_up_date"] >= str(t),
            "Renew clinical assessment and approval",
        )
        require(
            qualified(family.linked(s, r) or {}, t), "Network verification required"
        )
    if strict() and a == "arrive":
        require(c.get("request"), "Schedule a location-verified slot before check-in")
    if a == "arrive" and c.get("request"):
        require(
            c["request"]["state"] == "Reserved" and r["booking"].get("slot_id"),
            "Schedule coverage first",
        )
        require(
            distance(coordinates(p), c["request"]["point"]) <= 0.25,
            "Check-in is outside the 250 m visit area",
        )


def apply(q, tnt, s, a, data, t, actor, who):
    import care

    f = forms[a]
    if who != "demo" and who not in f["roles"]:
        abort(403)
    p = {k: text(data, k, 500) for k in f["fields"]}
    for k, opts in f["choices"].items():
        require(p[k] in opts)
    now = int(time.time())
    if a == "resume":
        require(
            q(
                "UPDATE operations SET state='queued',due=? WHERE tenant=? AND id=? AND state='blocked' AND tries=0",
                (now, tnt, p["operation"]),
            ).rowcount,
            "Only unattempted blocked work can resume",
        )
        return
    if a in ("take_call", "dispatch", "close_call"):
        emergency = lookup(L.open_cases(q, tnt), p["emergency"])
        key = emergency["id"]
        if a == "take_call":
            require(
                q(
                    "UPDATE responses SET owner=?,ack=? WHERE id=? AND ack IS NULL",
                    (actor, now, key),
                ).rowcount,
                "Already accepted",
            )
        else:
            require(
                emergency["owner"] == actor,
                "The responder who accepted the call must continue",
            )
            if a == "dispatch":
                oid = L.enqueue(
                    q, tnt, emergency["member"], "dispatch", key + p["service"], p
                )
                require(
                    json.loads(
                        q(
                            "SELECT payload FROM operations WHERE id=?", (oid,)
                        ).fetchone()[0]
                    )
                    == p,
                    "Duplicate dispatch request",
                )
            else:
                q(
                    "UPDATE responses SET closed=?,report=? WHERE id=?",
                    (now, json.dumps(p), key),
                )
        return
    if "provider" in p:
        v = lookup(s["providers"], p["provider"])
        car = v["carer"]
        if a == "screen":
            require(
                car.get("approved") and car.get("valid_until", "") >= str(t),
                "Complete primary and recurring checks first",
            )
            require(
                car.get("screening", {}).get("state") != "Pending",
                "Check already pending",
            )
            oid = L.enqueue(
                q, tnt, v["id"], "screen", uid(), dict(candidate=car["id"], **p)
            )
            car["screening"] = dict(state="Pending", job=oid, requested_by=actor)
        elif a == "clear":
            scr = car["screening"]
            require(
                scr["state"] == "Verified"
                and scr["until"] >= str(t)
                and car["approved"]
                and (who == "demo" or actor != scr["requested_by"]),
                "Independent review of verified checks required",
            )
            scr.update(state="Cleared", review=p["review"], reviewer=actor)
        elif a == "availability":
            day = date(p, "visit_date")
            require(
                day >= t and qualified(v, day),
                "Review caregiver clearance and availability date",
            )
            slots = car.setdefault("slots", [])
            require(
                not any(
                    x["slot"] == p["slot"]
                    and x["visit_date"] == p["visit_date"]
                    and not x.get("withdrawn")
                    for x in slots
                ),
                "Slot already offered",
            )
            slots.append(dict(id=uid(), point=coordinates(p), **p))
        else:
            slot = lookup(car["slots"], p["availability"])
            require(
                not slot.get("used")
                and not any(
                    (x["booking"] or {}).get("slot_id") == slot["id"]
                    and x["booking"].get("evv")
                    for x in s["items"]
                )
            )
            slot["withdrawn"] = True
        return
    if a in ("lead", "convert", "decline"):
        leads = s.setdefault("leads", [])
        if a == "lead":
            require(
                not any(x["contact_reference"] == p["contact_reference"] for x in leads)
            )
            lead = dict(id=uid(), state="Invited", **p)
            leads.append(lead)
            L.enqueue(
                q,
                tnt,
                lead["id"],
                "outreach",
                "invite",
                dict(contact=p["contact_reference"], template="enrollment"),
            )
        else:
            lead = lookup(leads, p["lead"])
            require(lead["state"] == "Invited")
            if a == "convert":
                domain.apply(s, "new", lead, t)
                lead.update(member=s["items"][-1]["id"], state="Converted")
            else:
                lead["state"] = "Declined"
        return
    if a == "approve_purchase":
        h = lookup(s["homes"], p["home"])
        item = h["stock"][p["item"]]
        require(
            item["count"] <= item["minimum"]
            and not item.get("pending")
            and not h.get("hold")
        )
        order = dict(
            id=uid(),
            cost=cents(p, "cost_USD"),
            count=care.number(p, "quantity", 1, 100000),
            state="Ordered",
            approver=actor,
            **p
        )
        item["pending"] = order["id"]
        h.setdefault("orders", []).append(order)
        L.enqueue(q, tnt, h["id"], "procure", order["id"], order)
        return
    if a == "receive_purchase":
        h = next(
            (
                v
                for v in s["homes"]
                if any(x["id"] == p["order_id"] for x in v.get("orders", []))
            ),
            None,
        )
        require(h)
        x = lookup(h["orders"], p["order_id"])
        require(x["state"] == "Confirmed" and (who == "demo" or x["approver"] != actor))
        item = h["stock"][x["item"]]
        item["count"] += x["count"]
        item.pop("pending", None)
        x.update(state="Received", delivery=p["delivery_reference"])
        h["purchases"].append(dict(x))
        L.post(
            q,
            tnt,
            h["id"],
            x["id"],
            "Inventory",
            "Payable",
            x["cost"],
            "purchase-" + x["id"],
        )
        return
    r = lookup(care.scope(s, who, actor), data["id"])
    m = r["id"]
    c = r.setdefault("care", {})
    if a not in (
        "critical_visit",
        "disconnect",
        "stop_sync",
        "reminders",
        "checkout",
        "release_transfer",
    ):
        require(r.get("consent") and r["state"] == "Active" and r["renew"] > str(t))
    if a == "critical_visit":
        visit = next((x for x in r["visits"] if x.get("receipt") == p["visit"]), None)
        require(visit, "Choose a completed visit")
        key = uid()
        c.setdefault("cases", []).append(
            dict(
                id=key,
                by=actor,
                opened=care.now(),
                severity="Critical",
                carer=visit["carer"],
                **p
            )
        )
        for v in s["providers"]:
            if v.get("carer", {}).get("id") == visit["carer"]:
                v["carer"].update(approved=False, reason="Critical visit review")
        L.incident(q, tnt, m, key, "Critical visit", now)
    elif a == "reserve_slot":
        require(
            t
            <= date(p, "earliest_date")
            <= date(p, "latest_date")
            < dt.date.fromisoformat(r["renew"])
        )
        if not r["booking"]:
            domain.apply(s, "request", dict(id=m, **p), t)
        b = r["booking"]
        require(
            not b.get("evv")
            and b["service"] == p["service"]
            and (not b.get("date") or b.get("slot_id")),
            "Use the service on the open request",
        )
        c["request"] = dict(
            **p, radius=care.number(p, "radius_km", 1, 500), point=coordinates(p)
        )
    elif a == "assessment":
        require(t <= date(p, "follow_up_date") <= t + dt.timedelta(days=365))
        if c.get("governance"):
            c.setdefault("prior_assessments", []).append(c["governance"])
        c["governance"] = dict(assessment=p, author=actor, state="Draft")
    elif a == "sign_plan":
        gov = c["governance"]
        require(
            c.get("plan")
            and gov["state"] in ("Draft", "Returned")
            and gov["author"] == actor
            and c["plan"][-1]["author"] == actor
        )
        gov.update(
            state="Signed", version=len(c["plan"]), signature=p["signature_reference"]
        )
    elif a == "review_plan":
        gov = c["governance"]
        require(
            gov["state"] == "Signed"
            and gov["version"] == len(c["plan"])
            and (who == "demo" or actor != gov["author"])
        )
        gov.update(
            state="Approved" if p["decision"] == "Approve" else "Returned",
            reviewer=actor,
            review=p["review"],
        )
    elif a == "checkout":
        bill = lookup(c["invoices"], p["invoice"])
        if who == "sponsor" and not (
            bill["payer"] == actor
            or (g.assignment == m and bill["ref"].startswith("Rent "))
        ):
            abort(403)
        require(
            bill["status"] == "Due"
            and not bill.get("checkout")
            and bill["due"] <= str(t),
            "Invoice is already in progress or not due",
        )
        bill["checkout"] = L.enqueue(
            q,
            tnt,
            m,
            "checkout",
            bill["id"],
            dict(invoice=bill["id"], amount=bill["amount"]),
        )
    elif a == "release_transfer":
        visit = next((x for x in r["visits"] if x["receipt"] == p["visit"]), None)
        bill = lookup(c["invoices"], p["invoice"])
        require(
            visit
            and visit.get("evv")
            and bill.get("charge")
            and not bill.get("allocated")
            and not visit.get("transfer"),
            "Use an unallocated paid checkout and a QA-approved visit",
        )
        ev = visit["evv"]
        require(
            0 < ev["authorized"] <= bill["amount"]
            and (who == "demo" or actor not in (ev["worker"], ev["approver"]))
        )
        require(
            not any(not x.get("closed") for x in c.get("cases", []))
            and not any(x["member"] == m for x in L.open_cases(q, tnt))
        )
        require(re.fullmatch("acct_[a-zA-Z0-9]+", p["destination"]))
        if who != "demo":
            require(
                json.loads(os.environ["TEST_BENEFICIARIES"])
                .get(tnt, {})
                .get(ev["carer"])
                == p["destination"],
                "Connect account is not registered to this worker",
            )
        oid = L.enqueue(
            q,
            tnt,
            m,
            "transfer",
            p["visit"],
            dict(
                receipt=p["visit"],
                amount=ev["authorized"],
                destination=p["destination"],
                charge=bill["charge"],
                released_by=actor,
            ),
        )
        visit["transfer"] = bill["allocated"] = oid
    elif a == "pair":
        import monitoring

        raw = q(
            "SELECT body FROM live_rooms WHERE tenant=? AND subject=?", (tnt, m)
        ).fetchone()
        require(
            monitoring.shared(r) and raw and json.loads(raw[0]).get("wearable"),
            "Enable sharing and wearables in Visits first",
        )
        require(re.fullmatch("[a-zA-Z0-9_-]{6,80}", p["device"]))
        require(
            q(
                "INSERT INTO devices VALUES(?,?,?,0,0) ON CONFLICT DO NOTHING",
                (tnt, p["device"], m),
            ).rowcount,
            "Device or member already paired",
        )
    elif a == "disconnect":
        q("DELETE FROM devices WHERE tenant=? AND subject=?", (tnt, m))
    elif a == "review_reading":
        raw = q(
            "SELECT body FROM live_rooms WHERE tenant=? AND subject=?", (tnt, m)
        ).fetchone()
        require(
            raw
            and any(
                str(z["at"]) == p["reading_time"]
                for arr in json.loads(raw[0]).get("vitals", {}).values()
                for z in arr
            )
        )
        c.setdefault("reading_reviews", []).append(dict(**p, by=actor))
    elif a == "start_sync":
        require(
            c.get("patient") and c.get("exchange", {}).get("expires_date", "") >= str(t)
        )
        c["sync"] = dict(id=uid(), minutes=int(p["interval_minutes"]), next=0)
    elif a == "stop_sync":
        c.pop("sync", None)
    elif a == "publish":
        row = lookup(c["records"], p["record"])
        require(
            row.get("source") == "local"
            and not row.get("sent")
            and not row.get("pending")
            and row["kind"] not in ("Patient", "Consent")
            and c["exchange"]["permission"] == "Import and export"
        )
        row["pending"] = L.enqueue(
            q,
            tnt,
            m,
            "publish",
            row["id"],
            dict(
                patient=c["patient"],
                row=row,
                permission=c["sync"]["id"],
                approval=p["approval"],
            ),
        )
    elif a == "reminders":
        c["reminders"] = p["preference"] == "Enable"


def consume(q, tnt, s, t):
    changed = False
    for oid, m, k, raw, result in q(
        "SELECT id,subject,kind,payload,result FROM operations WHERE tenant=? AND state='received'",
        (tnt,),
    ).fetchall():
        p = json.loads(raw)
        out = json.loads(result)
        state = "confirmed"
        try:
            if k == "screen":
                car = lookup(s["providers"], m)["carer"]
                scr = car["screening"]
                require(scr["job"] == oid and p["candidate"] == car["id"])
                scores = out["checks"]
                passed = all(
                    scores.get(x) is True
                    for x in ("identity", "license", "criminal", "references")
                ) and t <= dt.date.fromisoformat(out["expires"]) <= t + dt.timedelta(
                    days=366
                )
                scr.update(
                    state="Verified" if passed else "Hold",
                    until=out["expires"],
                    reference=out["reference"],
                )
                if not passed:
                    state = "review"
            elif k == "procure":
                order = lookup(lookup(s["homes"], m)["orders"], p["id"])
                order.update(state="Confirmed", reference=out["reference"])
            else:
                r = lookup(s["items"], m)
                c = r["care"]
                if k == "checkout":
                    bill = lookup(c["invoices"], p["invoice"])
                    require(
                        bill.get("checkout") == oid
                        and bill["status"] == "Due"
                        and bill["amount"] == p["amount"]
                    )
                    L.post(
                        q,
                        tnt,
                        m,
                        oid,
                        "Processor",
                        "Services",
                        p["amount"],
                        out["reference"],
                    )
                    bill.update(
                        status="Reconciled",
                        charge=out["reference"],
                        processor_reference=out["reference"],
                        at=dt.datetime.now(dt.timezone.utc).isoformat(),
                    )
                elif k == "transfer":
                    visit = next(x for x in r["visits"] if x.get("transfer") == oid)
                    L.post(
                        q,
                        tnt,
                        m,
                        oid,
                        "Caregiver expense",
                        "Processor",
                        p["amount"],
                        out["reference"],
                    )
                    visit["settlement"] = out["reference"]
                elif k in ("sync", "publish"):
                    require(L.eligible(q, tnt, m, k, p))
                    records = c.setdefault("records", [])
                    if k == "publish":
                        row = lookup(records, out["reference"])
                        row.pop("pending", None)
                        row["sent"] = True
                    else:
                        for x in out["records"]:
                            exchange.check(x["body"], c["patient"])
                        for x in out["records"]:
                            if not any(y["body"] == x["body"] for y in records):
                                records.append(x)
                        c["sync"]["last_success"] = int(time.time())
        except (ValueError, KeyError, StopIteration, TypeError, AttributeError):
            state = "review"
        q(
            "UPDATE operations SET state=?,payload=?,result=? WHERE id=?",
            (
                state,
                "{}" if k in ("publish", "sync") else raw,
                "{}" if k == "sync" else result,
                oid,
            ),
        )
        changed = True
    return changed


def advance(q, tnt, s, t):
    for r in s["items"]:
        c = r.get("care", {})
        if (
            not c
            or r["state"] != "Active"
            or not r.get("consent")
            or r["renew"] <= str(t)
        ):
            continue
        match(s, r, t)
        if c.get("reminders"):
            if r["renew"] <= str(t + dt.timedelta(days=7)):
                L.enqueue(
                    q,
                    tnt,
                    r["id"],
                    "remind",
                    "renew-" + r["renew"],
                    dict(template="renew"),
                )
            for bill in c.get("invoices", []):
                if bill["due"] <= str(t) and bill["status"] == "Due":
                    L.enqueue(
                        q,
                        tnt,
                        r["id"],
                        "remind",
                        bill["id"] + str(t),
                        dict(template="invoice", invoice=bill["id"]),
                    )
        sync = c.get("sync")
        now = int(time.time())
        if (
            sync
            and c.get("exchange", {}).get("expires_date", "") >= str(t)
            and now >= sync["next"]
        ):
            L.enqueue(
                q,
                tnt,
                r["id"],
                "sync",
                sync["id"] + str(sync["next"]),
                dict(
                    patient=c["patient"],
                    resources=[
                        "Observation",
                        "Condition",
                        "MedicationRequest",
                        "DiagnosticReport",
                    ],
                    permission=sync["id"],
                ),
            )
            sync["next"] = now + sync["minutes"] * 60


def decorate(q, tnt, s, view):
    who = view["role"]
    if who in ("admin", "demo"):
        jobs = L.history(q, tnt)
        for j in jobs:
            j["result"] = {
                k: v
                for k, v in j["result"].items()
                if k in ("reason", "reference", "pending")
            }
        view.update(
            operations=jobs,
            emergencies=L.open_cases(q, tnt),
            journal=L.finance(q, tnt),
            leads=s.get("leads", []),
        )
        for row in view["providers"]:
            car = lookup(s["providers"], row["id"]).get("carer", {})
            row.update(
                screening=car.get("screening"), availability=car.get("slots", [])
            )
        view["metrics"].update(
            {
                "Open calls": len(view["emergencies"]),
                "Partner exceptions": sum(
                    x["state"] in ("review", "blocked") for x in jobs
                ),
            }
        )
    for row in view["members"]:
        m = row["id"]
        data = row["data"]
        if who == "beneficiary":
            data["visit_receipts"] = [
                dict(receipt=x["receipt"], date=x["date"])
                for x in lookup(s["items"], m)["visits"]
            ]
        if who in ("admin", "demo", "sponsor"):
            for bill in data.get("invoices", []):
                if bill["status"] != "Due":
                    continue
                raw = q(
                    "SELECT result FROM operations WHERE tenant=? AND subject=? AND kind='checkout' AND state='waiting' AND id=?",
                    (
                        tnt,
                        m,
                        lookup(
                            lookup(s["items"], m)["care"]["invoices"], bill["id"]
                        ).get("checkout", ""),
                    ),
                ).fetchone()
                if raw:
                    data.setdefault("payment_links", []).append(
                        dict(invoice=bill["id"], url=json.loads(raw[0])["url"])
                    )
        if who in ("admin", "demo", "provider", "beneficiary"):
            dev = q(
                "SELECT device,seen FROM devices WHERE tenant=? AND subject=?", (tnt, m)
            ).fetchone()
            if dev:
                data["device_status"] = dict(
                    device=dev[0], last_seen=dev[1], stale=time.time() - dev[1] > 180
                )
            room = q(
                "SELECT body FROM live_rooms WHERE tenant=? AND subject=?", (tnt, m)
            ).fetchone()
            if (
                room
                and family.project(s, lookup(s["items"], m), family.today())["shared"]
            ):
                data["recent_readings"] = {
                    k: [z for z in arr if z["at"] >= time.time() - 3600]
                    for k, arr in json.loads(room[0]).get("vitals", {}).items()
                }
    return view
