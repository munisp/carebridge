"""Transactional partner queue. Leases and immutable request ids survive worker restarts."""

import os, json, time, uuid, hashlib, logging, requests
from common import require
import billing


def init(q):
    q(
        "CREATE TABLE IF NOT EXISTS operations (id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,kind TEXT,payload TEXT,state TEXT,created BIGINT,due BIGINT,tries INTEGER,result TEXT,lease TEXT,UNIQUE(tenant,kind,subject,id))"
    )
    q("CREATE INDEX IF NOT EXISTS operations_ready ON operations(state,due)")
    q(
        "CREATE TABLE IF NOT EXISTS responses (id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,reason TEXT,opened BIGINT,level INTEGER,owner TEXT,ack BIGINT,closed BIGINT,report TEXT)"
    )
    q("CREATE INDEX IF NOT EXISTS responses_open ON responses(closed,ack,opened)")
    q(
        "CREATE TABLE IF NOT EXISTS devices (tenant TEXT, device TEXT, subject TEXT, serial BIGINT, seen BIGINT,PRIMARY KEY(tenant,device),UNIQUE(tenant,subject))"
    )
    q(
        "CREATE TABLE IF NOT EXISTS journals (id TEXT PRIMARY KEY,tenant TEXT,subject TEXT, debit TEXT,credit TEXT,cents BIGINT,reference TEXT,UNIQUE(tenant,reference))"
    )


def enqueue(q, t, m, kind, key, p):
    oid = hashlib.sha256(json.dumps([t, m, kind, key]).encode()).hexdigest()[:32]
    now = int(time.time())
    q(
        "INSERT INTO operations VALUES(?,?,?,?,?,'queued',?,?,0,'{}','') ON CONFLICT DO NOTHING",
        (oid, t, m, kind, json.dumps(p), now, now),
    )
    return oid


def incident(q, t, m, key, reason, now):
    q(
        "INSERT INTO responses VALUES(?,?,?,?,?,0,NULL,NULL,NULL,NULL) ON CONFLICT DO NOTHING",
        (key, t, m, reason, int(now)),
    )
    enqueue(q, t, m, "on_call", key, dict(case=key, level=0))


def escalate(q, now):
    for key, t, m, opened, level in q(
        "SELECT id,tenant,subject,opened,level FROM responses WHERE closed IS NULL AND ack IS NULL AND level<2"
    ).fetchall():
        if now - opened >= (60, 180)[level]:
            if q(
                "UPDATE responses SET level=level+1 WHERE id=? AND level=? AND ack IS NULL AND closed IS NULL",
                (key, level),
            ).rowcount:
                enqueue(
                    q,
                    t,
                    m,
                    "on_call",
                    key + "-" + str(level + 1),
                    dict(case=key, level=level + 1),
                )


def open_cases(q, t):
    return [
        dict(id=x, member=m, reason=r, opened=at, level=n, owner=o, ack=a)
        for x, m, r, at, n, o, a in q(
            "SELECT id,subject,reason,opened,level,owner,ack FROM responses WHERE tenant=? AND closed IS NULL ORDER BY opened",
            (t,),
        ).fetchall()
    ]


def history(q, t):
    return [
        dict(id=k, member=m, kind=a, state=b, tries=n, created=at, result=json.loads(v))
        for k, m, a, b, n, at, v in q(
            "SELECT id,subject,kind,state,tries,created,result FROM operations WHERE tenant=? ORDER BY created DESC LIMIT 250",
            (t,),
        ).fetchall()
    ]


def post(q, t, m, oid, debit, credit, amount, ref):
    require(type(amount) == int and amount > 0 and debit != credit and ref)
    q(
        "INSERT INTO journals VALUES(?,?,?,?,?,?,?)",
        (oid, t, m, debit, credit, amount, ref),
    )

    import integrations

    integrations.stage(q, t, oid, 0, True)


def finance(q, t):
    return [
        dict(debit=d, credit=c, cents=n, entries=k)
        for d, c, n, k in q(
            "SELECT debit,credit,SUM(cents),COUNT(*) FROM journals WHERE tenant=? GROUP BY debit,credit",
            (t,),
        ).fetchall()
    ]


def stripe_get(path):
    r = requests.get(
        "https://api.stripe.com/v1/" + path,
        auth=(os.environ["STRIPE_KEY"], ""),
        allow_redirects=False,
        timeout=8,
    )
    require(r.status_code == 200)
    return r.json()


def stripe_order(oid, kind, p, prior):
    require(os.environ["STRIPE_KEY"].startswith("sk_test_"), "Test account required")
    if kind == "transfer":
        x = billing.remote(
            "transfers",
            {
                "amount": p["amount"],
                "currency": "usd",
                "destination": p["destination"],
                "source_transaction": p["charge"],
                "transfer_group": oid,
            },
            oid,
        )
        require(
            x["transfer_group"] == oid
            and x["destination"] == p["destination"]
            and x["source_transaction"] == p["charge"]
            and x["id"].startswith("tr_")
            and not x.get("reversed")
            and x["amount"] == p["amount"]
            and x["currency"] == "usd"
            and x["livemode"] is False
        )
        return dict(reference=x["id"])
    if not prior:
        url = os.environ["PUBLIC_URL"].rstrip("/") + "/desk.html"
        require(url.startswith("https://"))
        x = billing.remote(
            "checkout/sessions",
            {
                "mode": "payment",
                "success_url": url,
                "cancel_url": url,
                "client_reference_id": oid,
                "line_items[0][price_data][currency]": "usd",
                "line_items[0][price_data][product_data][name]": "Care services",
                "line_items[0][price_data][unit_amount]": p["amount"],
                "line_items[0][quantity]": 1,
            },
            oid,
        )
        require(
            x["url"].startswith("https://checkout.stripe.com/")
            and x["id"].startswith("cs_test_")
            and x["livemode"] is False
        )
        return dict(pending=True, session=x["id"], url=x["url"])
    x = stripe_get("checkout/sessions/" + prior["session"])
    require(
        x["client_reference_id"] == oid
        and x["id"] == prior["session"]
        and x["currency"] == "usd"
        and x["amount_total"] == p["amount"]
        and x["livemode"] is False
    )
    if x["status"] == "expired":
        return dict(failed=True, reason="Expired checkout")
    if x["payment_status"] != "paid":
        return prior
    intent = stripe_get("payment_intents/" + x["payment_intent"])
    require(
        intent["amount_received"] == p["amount"]
        and intent["currency"] == "usd"
        and intent["status"] == "succeeded"
        and intent["latest_charge"].startswith("ch_")
    )
    return dict(reference=intent["latest_charge"])


def execute(oid, t, m, kind, p, prior):
    require(os.environ.get("AUTOMATION_TENANT") == t)
    if kind in ("checkout", "transfer"):
        return stripe_order(oid, kind, p, prior)
    if kind == "sync":
        import exchange

        c = {"patient": p["patient"], "records": []}
        for resource in p["resources"]:
            exchange.run(c, "import", {"resource": resource}, t, "scheduler")
        return dict(records=c["records"])
    if kind == "publish":
        import exchange

        exchange.run(
            dict(patient=p["patient"], records=[p["row"]]),
            "export",
            {"record": p["row"]["id"]},
            t,
            "scheduler",
        )
        return dict(reference=p["row"]["id"])
    base = os.environ["PARTNER_URL"].rstrip("/")
    require(base.startswith("https://") and os.environ["PARTNER_KEY"])
    r = requests.post(
        base + "/v1/" + kind,
        json=dict(id=oid, subject=m, fields=p),
        headers={
            "Authorization": "Bearer " + os.environ["PARTNER_KEY"],
            "Idempotency-Key": oid,
        },
        timeout=8,
        allow_redirects=False,
    )
    require(r.status_code in (200, 202))
    data = r.json()
    require(data["id"] == oid)
    if data["status"] == "pending":
        return dict(pending=True)
    if data["status"] == "declined":
        return dict(failed=True, reason="Partner declined")
    require(
        data["status"] == "confirmed"
        and isinstance(data["reference"], str)
        and 0 < len(data["reference"]) <= 128
    )
    out = dict(reference=data["reference"])
    if kind == "screen":
        require(data["candidate"] == p["candidate"])
        out.update(checks=data["checks"], expires=data["expires"])
    return out


def eligible(q, t, m, kind, p):
    if kind == "on_call":
        return bool(
            q(
                "SELECT 1 FROM responses WHERE id=? AND tenant=? AND ack IS NULL AND closed IS NULL",
                (p["case"], t),
            ).fetchone()
        )
    if kind == "dispatch":
        return bool(
            q(
                "SELECT 1 FROM responses WHERE id=? AND tenant=? AND owner IS NOT NULL AND closed IS NULL",
                (p["emergency"], t),
            ).fetchone()
        )
    raw = q("SELECT body FROM spaces WHERE tenant=?", (t,)).fetchone()
    if not raw:
        return False
    s = json.loads(raw[0])
    if kind == "screen":
        return any(
            v.get("carer", {}).get("id") == p["candidate"] for v in s["providers"]
        )
    if kind == "procure":
        return any(h["id"] == m and not h.get("hold") for h in s.get("homes", []))
    if kind == "outreach":
        return any(x["id"] == m and x["state"] == "Invited" for x in s.get("leads", []))
    r = next((x for x in s["items"] if x["id"] == m), {})
    c = r.get("care", {})
    if kind == "transfer":
        return (
            not any(not x.get("closed") for x in c.get("cases", []))
            and not q(
                "SELECT 1 FROM responses WHERE tenant=? AND subject=? AND closed IS NULL",
                (t, m),
            ).fetchone()
        )
    if kind == "checkout":
        return any(
            x["id"] == p["invoice"] and x["status"] == "Due"
            for x in c.get("invoices", [])
        )
    if not r.get("consent") or r.get("state") != "Active":
        return False
    import family

    if r["renew"] <= str(family.today()):
        return False
    if kind in ("sync", "publish"):
        grant = c.get("exchange", {})
        return bool(
            c.get("sync")
            and c["sync"]["id"] == p["permission"]
            and c.get("patient") == p["patient"]
            and grant.get("expires_date", "") >= str(family.today())
            and (kind == "sync" or grant.get("permission") == "Import and export")
        )
    if kind == "remind":
        return c.get("reminders") is True and (
            p["template"] != "invoice"
            or any(
                b["id"] == p["invoice"] and b["status"] == "Due"
                for b in c.get("invoices", [])
            )
        )
    return False


def work(db, dsn, handler=None, urgent=False, limit=10, only=None):
    # Network work takes place outside the claim transaction. Never infer success on a timeout.
    for _ in range(limit):
        now = int(time.time())
        with db() as q:
            if urgent:
                escalate(q, now)
            op = q(
                "SELECT id,tenant,subject,kind,payload,tries,result,created FROM operations WHERE state IN ('queued','waiting','running') AND due<=? AND (?='' OR tenant=?) AND kind "
                + ("IN" if urgent else "NOT IN")
                + " ('on_call','dispatch') ORDER BY due,created LIMIT 1"
                + (" FOR UPDATE SKIP LOCKED" if dsn else ""),
                (now, only or "", only or ""),
            ).fetchone()
            if not op:
                return
            oid, t, m, k, raw, n, prev, created = op
            payload = json.loads(raw)
            if k == "transfer" and (
                q(
                    "SELECT 1 FROM payout_holds WHERE tenant=? AND subject=?", (t, m)
                ).fetchone()
                or not eligible(q, t, m, k, payload)
            ):
                q(
                    "UPDATE operations SET state=? WHERE id=?",
                    ("review" if n else "held", oid),
                )
                continue
            if not eligible(q, t, m, k, payload):
                q(
                    "UPDATE operations SET state=? WHERE id=?",
                    ("review" if n else "cancelled", oid),
                )
                continue
            if handler is None and (
                os.getenv("AUTOMATION_TENANT") != t
                or os.getenv("MODE") != "deployed"
                or (
                    k in ("transfer", "checkout")
                    and not os.getenv("STRIPE_KEY", "").startswith("sk_test_")
                )
                or (
                    k not in ("transfer", "checkout", "sync", "publish")
                    and not (os.getenv("PARTNER_URL") and os.getenv("PARTNER_KEY"))
                )
            ):
                q("UPDATE operations SET state='blocked' WHERE id=?", (oid,))
                continue
            if (
                now - created >= 82800
                and k in ("transfer", "checkout")
                and not json.loads(prev)
            ):
                q("UPDATE operations SET state='review' WHERE id=?", (oid,))
                continue
            lease = uuid.uuid4().hex
            q(
                "UPDATE operations SET state='running',due=?,tries=tries+1,lease=? WHERE id=?",
                (now + 300, lease, oid),
            )
        try:
            result = (handler or execute)(oid, t, m, k, payload, json.loads(prev))
            state = (
                "review"
                if result.get("failed")
                else "waiting" if result.get("pending") else "received"
            )
            if state == "received" and k not in (
                "screen",
                "transfer",
                "checkout",
                "sync",
                "publish",
                "procure",
            ):
                state = "confirmed"
            due = now + 30
            if state == "waiting" and now - created > 86400:
                state = "review"
            encoded = json.dumps(result, allow_nan=False)
        except Exception:
            state = "review" if n >= 4 else "queued"
            due = now + min(120, 5 * 2 ** min(n, 5))
            encoded = prev
            logging.warning("Partner response unavailable for %s (%s)", oid, k)
        with db() as q:
            q(
                "UPDATE operations SET state=?,due=?,result=? WHERE id=? AND lease=? AND state='running'",
                (state, due, encoded, oid, lease),
            )
