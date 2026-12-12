"""Human decision gates and the derived worklist. All writes share the membership lock."""

import json, time, datetime as dt
from common import require, text, uid
from flask import abort
import logistics as L

EXTRA = {
    "acknowledge": "safeguarding_reviewer",
    "resolve": "safeguarding_reviewer",
    "authorize": "quality_reviewer",
    "receipt": "finance_reviewer",
    "approve_purchase": "finance_reviewer",
    "receive_purchase": "inventory_reviewer",
    "lift_hold": "finance_reviewer",
    "offer_handoff": "responder",
    "accept_handoff": "responder",
    "withdraw_handoff": "responder",
    "fallback_close": "responder",
    "review_exception": "operations_reviewer",
    "restore_transfer": "finance_reviewer",
}
ACTIONS = {
    "hold_transfers": "reason",
    "lift_hold": "hold review",
    "offer_handoff": "emergency recipient reason",
    "accept_handoff": "emergency",
    "withdraw_handoff": "emergency reason",
    "fallback_close": "emergency handoff outcome offline_reference",
    "review_exception": "operation finding evidence",
    "restore_transfer": "operation review",
}


def init(q):
    q(
        "CREATE TABLE IF NOT EXISTS decisions(tenant TEXT,revision BIGINT,stamp BIGINT,actor TEXT,authority TEXT,action TEXT,subject TEXT,target TEXT,summary TEXT,PRIMARY KEY(tenant,revision))"
    )
    q(
        "CREATE TABLE IF NOT EXISTS payout_holds(tenant TEXT,subject TEXT,id TEXT,owner TEXT,reason TEXT,started BIGINT,PRIMARY KEY(tenant,subject))"
    )
    q(
        "CREATE TABLE IF NOT EXISTS handoffs(tenant TEXT,incident TEXT,proposer TEXT,recipient TEXT,reason TEXT,offered BIGINT,PRIMARY KEY(tenant,incident))"
    )
    q(
        "CREATE TABLE IF NOT EXISTS exception_reviews(tenant TEXT,operation TEXT,reviewer TEXT,finding TEXT,evidence TEXT,stamp BIGINT,PRIMARY KEY(tenant,operation))"
    )


def pending(q, t, m):
    return q(
        "SELECT id,owner,reason,started FROM payout_holds WHERE tenant=? AND subject=?",
        (t, m),
    ).fetchone()


def call(q, t, key):
    row = q(
        "SELECT subject,owner FROM responses WHERE tenant=? AND id=? AND closed IS NULL",
        (t, key),
    ).fetchone()
    require(row, "Choose an open response")
    return row


def dispatch_states(q, t, m, key):
    return [
        dict(id=i, state=s, service=p["service"])
        for i, s, raw in q(
            "SELECT id,state,payload FROM operations WHERE tenant=? AND subject=? AND kind='dispatch'",
            (t, m),
        ).fetchall()
        if (p := json.loads(raw)).get("emergency") == key
    ]


def member(s, m):
    r = next((x for x in s["items"] if x["id"] == m), None)
    require(r, "Select a member")
    return r


def gate(q, t, s, a, p, actor, demo):
    m = p.get("id")
    if a in ("release_transfer", "authorize"):
        require(
            not pending(q, t, m),
            "An independent finance review must lift the payment hold",
        )
    if a == "review_plan" and p.get("decision") == "Approve":
        import family

        require(
            member(s, m)["care"]["governance"]["assessment"]["follow_up_date"]
            >= str(family.today()),
            "Assessment expired",
        )
    if a == "resolve":
        r = member(s, m)
        x = next((x for x in r["care"]["cases"] if x["id"] == p["case"]), None)
        require(x)
        if x["severity"] == "Critical":
            require(
                not q(
                    "SELECT 1 FROM responses WHERE tenant=? AND subject=? AND closed IS NULL",
                    (t, m),
                ).fetchone(),
                "Document response handoff before closing a critical investigation",
            )
            require(
                demo or actor != x.get("acknowledged_by"),
                "Independent safeguarding review required",
            )
    if a in (
        "take_call",
        "dispatch",
        "close_call",
        "offer_handoff",
        "accept_handoff",
        "withdraw_handoff",
        "fallback_close",
    ):
        key = p["emergency"]
        m, owner = call(q, t, key)
        if a in ("close_call", "fallback_close"):
            require(
                actor == owner, "Only the responsible responder can close this call"
            )
            require(
                not q(
                    "SELECT 1 FROM handoffs WHERE tenant=? AND incident=?", (t, key)
                ).fetchone(),
                "Complete or withdraw the handoff first",
            )
            states = dispatch_states(q, t, m, key)
            if a == "close_call":
                require(
                    all(x["state"] == "confirmed" for x in states),
                    "Unconfirmed dispatch. Confirm external assistance independently and document fallback.",
                )
            else:
                require(
                    any(x["state"] != "confirmed" for x in states),
                    "Use normal closure for confirmed requests",
                )
    return m


def apply(q, t, s, a, data, actor, who):
    if who not in ("admin", "demo"):
        abort(403)
    p = {k: text(data, k, 350) for k in ACTIONS[a].split()}
    m = data.get("id")
    now = int(time.time())
    if a in ("hold_transfers", "lift_hold"):
        member(s, m)
        row = pending(q, t, m)
        if a == "hold_transfers":
            require(not row, "Already held")
            q(
                "INSERT INTO payout_holds VALUES(?,?,?,?,?,?)",
                (t, m, uid(), actor, p["reason"], now),
            )
            q(
                "UPDATE operations SET state='held' WHERE tenant=? AND subject=? AND kind='transfer' AND state IN ('blocked','queued') AND tries=0",
                (t, m),
            )
        else:
            require(row and p["hold"] == row[0], "Select the current hold")
            require(
                who == "demo" or actor != row[1],
                "Another finance reviewer must lift the hold",
            )
            require(
                safe_to_pay(q, t, s, m),
                "Resolve urgent calls and open investigations first",
            )
            q("DELETE FROM payout_holds WHERE tenant=? AND subject=?", (t, m))
    elif a in ("review_exception", "restore_transfer"):
        row = q(
            "SELECT subject,kind,state,tries,payload,created FROM operations WHERE tenant=? AND id=?",
            (t, p["operation"]),
        ).fetchone()
        require(row, "Unknown operation")
        m, kind, state, n, raw, created = row
        if a == "review_exception":
            require(state == "review", "Choose a partner exception")
            require(
                q(
                    "INSERT INTO exception_reviews VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                    (t, p["operation"], actor, p["finding"], p["evidence"], now),
                ).rowcount,
                "Already reviewed",
            )
        else:
            require(
                kind == "transfer"
                and state == "held"
                and n == 0
                and now - created < 82800,
                "Only recent unattempted transfers can be reapproved",
            )
            require(
                not pending(q, t, m) and safe_to_pay(q, t, s, m), "Payment is on hold"
            )
            payload = json.loads(raw)
            visit = next(
                (
                    x
                    for x in member(s, m)["visits"]
                    if x.get("transfer") == p["operation"]
                ),
                None,
            )
            require(visit and visit["evv"]["authorized"] == payload["amount"])
            ev = visit["evv"]
            require(
                who == "demo"
                or actor not in (ev["worker"], ev["approver"], payload["released_by"]),
                "Independent reapproval required",
            )
            require(
                q(
                    "UPDATE operations SET state='queued',due=? WHERE tenant=? AND id=? AND state='held' AND tries=0",
                    (now, t, p["operation"]),
                ).rowcount
            )
    else:
        key = p["emergency"]
        m, owner = call(q, t, key)
        if a == "offer_handoff":
            require(
                owner == actor and actor != p["recipient"], "Choose another responder"
            )
            require(
                q(
                    "INSERT INTO handoffs VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                    (t, key, actor, p["recipient"], p["reason"], now),
                ).rowcount,
                "A handoff is pending",
            )
        elif a == "fallback_close":
            require(owner == actor)
            q(
                "UPDATE responses SET closed=?,report=? WHERE tenant=? AND id=?",
                (now, json.dumps(p), t, key),
            )
            for job in dispatch_states(q, t, m, key):
                q(
                    "UPDATE operations SET state=CASE WHEN tries=0 THEN 'cancelled' ELSE 'review' END WHERE tenant=? AND id=? AND state IN ('queued','waiting','blocked')",
                    (t, job["id"]),
                )
        else:
            offer = q(
                "SELECT proposer,recipient FROM handoffs WHERE tenant=? AND incident=?",
                (t, key),
            ).fetchone()
            require(offer and owner == offer[0], "No active handoff")
            if a == "accept_handoff":
                require(actor == offer[1], "Only the named responder may accept")
                require(
                    q(
                        "UPDATE responses SET owner=? WHERE tenant=? AND id=? AND owner=? AND closed IS NULL",
                        (actor, t, key, owner),
                    ).rowcount
                )
            else:
                require(owner == actor)
            q("DELETE FROM handoffs WHERE tenant=? AND incident=?", (t, key))
    return m


def safe_to_pay(q, t, s, m):
    return (
        not any(
            not x.get("closed") for x in member(s, m).get("care", {}).get("cases", [])
        )
        and not q(
            "SELECT 1 FROM responses WHERE tenant=? AND subject=? AND closed IS NULL",
            (t, m),
        ).fetchone()
    )


def record(q, t, s, a, p, actor, m, rev, role):
    target = next(
        (
            p[k]
            for k in (
                "emergency",
                "case",
                "visit",
                "hold",
                "operation",
                "provider",
                "invoice",
                "order_id",
            )
            if p.get(k)
        ),
        m,
    )
    if a in ("screen", "clear", "certify", "score"):
        m = target = p["provider"]
    if a == "hold_transfers":
        target = pending(q, t, m)[0]
    if a == "acknowledge":
        x = next(x for x in member(s, m)["care"]["cases"] if x["id"] == target)
        x["acknowledged_by"] = actor
    if a == "resolve":
        x = next(x for x in member(s, m)["care"]["cases"] if x["id"] == target)
        x["resolved_by"] = actor
    if a == "authorize":
        target = member(s, m)["visits"][-1]["receipt"]
    if a == "critical_visit" or a == "incident":
        target = member(s, m)["care"]["cases"][-1]["id"]
    if a in ("sign_plan", "review_plan"):
        target = "plan-" + str(member(s, m)["care"]["governance"]["version"])
    summary = {
        k: p[k]
        for k in (
            "decision",
            "amount_USD",
            "service",
            "recipient",
            "severity",
            "invoice",
        )
        if k in p
    }
    if a in ACTIONS:
        summary.update(
            {
                k: p[k]
                for k in ACTIONS[a].split()
                if k in ("review", "reason", "evidence", "finding", "offline_reference")
            }
        )
    q(
        "INSERT INTO decisions VALUES(?,?,?,?,?,?,?,?,?)",
        (t, rev, int(time.time()), actor, role, a, m, target, json.dumps(summary)),
    )


def board(q, t, s, actor, view):
    if view["role"] not in ("admin", "demo"):
        return view
    work = []
    demo = view["role"] == "demo"
    emergencies = {e["member"] for e in view["emergencies"]}
    blocked = emergencies | {
        m["id"]
        for m in s["items"]
        if any(not x.get("closed") for x in m.get("care", {}).get("cases", []))
    }

    def exclude(condition):
        if condition:
            work[-1]["enabled"] = False

    def add(area, subject, title, action, fields=None, urgent=False, detail=""):
        work.append(
            dict(
                area=area,
                member=subject,
                title=title,
                action=action,
                fields=fields or {},
                urgent=urgent,
                detail=detail,
                enabled=action in view["forms"],
            )
        )

    offers = {
        i: dict(sender=x, recipient=y, reason=z, offered=at)
        for i, x, y, z, at in q(
            "SELECT incident,proposer,recipient,reason,offered FROM handoffs WHERE tenant=?",
            (t,),
        ).fetchall()
    }
    for e in view["emergencies"]:
        key = e["id"]
        m = e["member"]
        offer = offers.get(key)
        e["handoff"] = offer
        e["dispatches"] = dispatch_states(q, t, m, key)
        action = "take_call" if not e["owner"] else "close_call"
        if offer:
            action = (
                "accept_handoff" if actor == offer["recipient"] else "withdraw_handoff"
            )
        elif action == "close_call" and any(
            x["state"] != "confirmed" for x in e["dispatches"]
        ):
            action = "fallback_close"
        add(
            "Response",
            m,
            e["reason"],
            action,
            dict(emergency=key),
            True,
            (
                "Awaiting acceptance"
                if not e["owner"]
                else "Owner • "
                + e["owner"]
                + (" → " + offer["recipient"] if offer else "")
            ),
        )
        if e["owner"] and actor != (
            offer["recipient"] if action == "accept_handoff" else e["owner"]
        ):
            work[-1]["enabled"] = False
    holds = {}
    for m, i, owner, reason, at in q(
        "SELECT subject,id,owner,reason,started FROM payout_holds WHERE tenant=?", (t,)
    ).fetchall():
        holds[m] = dict(id=i, owner=owner, reason=reason, started=at)
        add("Finance", m, "Payment hold", "lift_hold", dict(hold=i), False, reason)
        exclude(m in blocked or (not demo and owner == actor))
    for m in s["items"]:
        c = m.get("care", {})
        mid = m["id"]
        for x in c.get("cases", []):
            if x.get("closed"):
                continue
            hours = (
                dt.datetime.now(dt.timezone.utc)
                - dt.datetime.fromisoformat(x["opened"])
            ).total_seconds() / 3600
            late = hours > 48 or (not x.get("ack") and hours > 2)
            add(
                "Safeguarding",
                mid,
                x["severity"],
                "resolve" if x.get("ack") else "acknowledge",
                dict(case=x["id"]),
                late or x["severity"] == "Critical",
                ("Overdue · " if late else "") + x.get("owner", "Unassigned"),
            )
            if x.get("ack"):
                exclude(not demo and actor == x["by"])
                if x["severity"] == "Critical":
                    exclude(
                        mid in emergencies
                        or (not demo and actor == x.get("acknowledged_by"))
                    )
        if c.get("governance", {}).get("state") == "Signed":
            add(
                "Clinical",
                mid,
                "Signed care plan",
                "review_plan",
                detail="Version " + str(c["governance"]["version"]),
            )
            exclude(not demo and actor == c["governance"]["author"])
        ev = (m.get("booking") or {}).get("evv", {})
        if ev.get("decision") == "Accept":
            add("Quality", mid, "Review visit evidence", "authorize")
            exclude(
                mid in holds or mid in blocked or (not demo and actor == ev["worker"])
            )
        for visit in m["visits"]:
            if (
                visit.get("evv", {}).get("authorized")
                and not visit.get("transfer")
                and any(
                    x.get("charge") and not x.get("allocated")
                    for x in c.get("invoices", [])
                )
            ):
                add(
                    "Finance",
                    mid,
                    "Review transfer",
                    "release_transfer",
                    dict(visit=visit["receipt"]),
                    detail="USD %.2f" % (visit["evv"]["authorized"] / 100),
                )
                exclude(
                    mid in holds
                    or mid in blocked
                    or (
                        not demo
                        and actor in (visit["evv"]["worker"], visit["evv"]["approver"])
                    )
                )
    for v in view["providers"]:
        if (v.get("screening") or {}).get("state") == "Verified":
            add(
                "Network",
                None,
                "Review verified checks",
                "clear",
                dict(provider=v["id"]),
                False,
                v["name"],
            )
            exclude(not demo and actor == v["screening"]["requested_by"])
    for i, m, k, status, raw, created in q(
        "SELECT id,subject,kind,state,payload,created FROM operations o WHERE tenant=? AND (state='held' OR (state='review' AND NOT EXISTS(SELECT 1 FROM exception_reviews e WHERE e.tenant=o.tenant AND e.operation=o.id)))",
        (t,),
    ).fetchall():
        add(
            "Partners",
            m,
            "Held transfer" if status == "held" else "Review " + k,
            "restore_transfer" if status == "held" else "review_exception",
            dict(operation=i),
            k in ("dispatch", "on_call"),
            i,
        )
        if status == "held":
            payload = json.loads(raw)
            row = member(s, m)
            ev = next((x["evv"] for x in row["visits"] if x.get("transfer") == i), {})
            work[-1][
                "detail"
            ] = f"{payload['receipt']} · USD {payload['amount']/100:.2f} · {payload['destination']}"
            exclude(
                m in holds
                or m in blocked
                or time.time() - created >= 82800
                or (
                    not demo
                    and actor
                    in (ev.get("worker"), ev.get("approver"), payload["released_by"])
                )
            )
    view.update(
        review_queue=sorted(work, key=lambda x: not x["urgent"]),
        holds=holds,
        decisions=[
            dict(
                revision=n,
                at=at,
                actor=user,
                authority=role,
                action=a,
                subject=m,
                target=target,
                summary=json.loads(note),
            )
            for n, at, user, role, a, m, target, note in q(
                "SELECT revision,stamp,actor,authority,action,subject,target,summary FROM decisions WHERE tenant=? ORDER BY revision DESC LIMIT 100",
                (t,),
            ).fetchall()
        ],
    )
    return view
