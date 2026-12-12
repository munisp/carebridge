"""Durable family notifications, with provider receipt polling. No emergency dispatch."""

import logistics
import os, time, re, uuid, json, requests, logging


def enabled():
    return os.getenv("FAMILY_ALERTS") == "live" and os.getenv("MODE") == "deployed"


def init(q):
    q(
        "CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY,tenant TEXT,subject TEXT,incident TEXT,actor TEXT,channel TEXT,status TEXT,sid TEXT,due BIGINT,created BIGINT,tries INT, UNIQUE(incident,actor,channel))"
    )
    q("CREATE INDEX IF NOT EXISTS deliveries_due ON deliveries(status,due)")


def cancel(q, t, id):
    q(
        "UPDATE deliveries SET status='cancelled' WHERE tenant=? AND subject=? AND status='queued'",
        (t, id),
    )


def enroll(q, t, id, x, actor, p, phone):
    channels = p["channels"]
    if not isinstance(channels, list) or set(channels) - {"SMS", "WhatsApp"}:
        raise ValueError("Invalid channel")
    dest = x.setdefault("recipients", {})
    if channels:
        if not phone or not re.fullmatch(r"\+[1-9]\d{7,14}", phone):
            raise ValueError(
                "Verify your mobile number with the identity provider first"
            )
        if p.get("optIn") is not True:
            raise ValueError("Explicit channel consent required")
        if actor not in dest and len(dest) >= 8:
            raise ValueError("Family contact limit reached")
        dest[actor] = dict(phone=phone, channels=sorted(set(channels)), at=time.time())
    else:
        dest.pop(actor, None)
    q(
        "UPDATE deliveries SET status='cancelled' WHERE tenant=? AND subject=? AND actor=? AND status='queued'",
        (t, id, actor),
    )


def open_incident(q, t, id, x, kind, now):
    prev = x.get("incident", {})
    if prev and now - prev["at"] < 60 and prev["kind"] == kind:
        return
    if kind == "Device rule" and now - x.get("auto", 0) < 900:
        return
    if kind == "Device rule":
        x["auto"] = now
    ref = uuid.uuid4().hex
    logistics.incident(q, t, id, ref, kind, now)
    x["incident"] = dict(id=ref, at=now, kind=kind)
    for actor, contact in x.get("recipients", {}).items():
        for channel in contact["channels"]:
            q(
                "INSERT INTO deliveries VALUES(?,?,?,?,?,?,?,NULL,?,?,0)",
                (
                    uuid.uuid4().hex,
                    t,
                    id,
                    ref,
                    actor,
                    channel,
                    "queued" if enabled() else "simulated",
                    int(now),
                    int(now),
                ),
            )


def summary(q, incident):
    return [
        dict(channel=c, status=s, count=n)
        for c, s, n in q(
            "SELECT channel,status,count(*) FROM deliveries WHERE incident=? GROUP BY channel,status",
            (incident,),
        ).fetchall()
    ]


def client():
    from twilio.rest import Client
    from twilio.http.http_client import TwilioHttpClient

    return Client(
        os.environ["TWILIO_ACCOUNT_SID"],
        os.environ["TWILIO_AUTH_TOKEN"],
        http_client=TwilioHttpClient(timeout=5),
    )


def send(channel, phone):
    if channel == "WhatsApp":
        return client().messages.create(
            to="whatsapp:" + phone,
            from_="whatsapp:" + os.environ["WA_FROM"],
            content_sid=os.environ["WA_TEMPLATE_SID"],
            validity_period=300,
        )
    return client().messages.create(
        to=phone,
        from_=os.environ["SMS_FROM"],
        body="CareBridge: Urgent family update. Open CareBridge and contact your family now. Do not wait for this message to get local emergency help. Reply STOP to opt out.",
        validity_period=300,
    )


def poll(sid):
    return client().messages(sid).fetch().status


def current(db, lock, t, id, actor, channel, created):
    import monitoring

    with db() as q:
        row = q("SELECT body FROM spaces WHERE tenant=?" + lock, (t,)).fetchone()
        if not row:
            return
        r = next((r for r in json.loads(row[0])["items"] if r["id"] == id), None)
        row = q(
            "SELECT body FROM live_rooms WHERE tenant=? AND subject=?" + lock, (t, id)
        ).fetchone()
        if not row or not r or not monitoring.shared(r):
            return
        x = json.loads(row[0])
        contact = x.get("recipients", {}).get(actor, {})
        if (
            "alerts" in x.get("allowed", [])
            and channel in contact.get("channels", [])
            and int(contact["at"]) <= created
        ):
            return contact["phone"]


def run(db, dsn):
    if not enabled():
        return
    now = int(time.time())
    with db() as q:
        q(
            "UPDATE deliveries SET status='unknown' WHERE status='sending' AND due<?",
            (now,),
        )
        rows = q(
            "SELECT id,tenant,subject,actor,channel,status,sid,created,tries FROM deliveries WHERE status IN ('queued','accepted') AND due<=? ORDER BY CASE WHEN status='queued' THEN 0 ELSE 1 END,created LIMIT 30",
            (now,),
        ).fetchall()
    for key, t, id, actor, channel, state, sid, created, n in rows:
        now = int(time.time())
        with db() as q:
            if not q(
                "UPDATE deliveries SET status='sending',due=?,tries=tries+1 WHERE id=? AND status=? AND tries=?",
                (now + 45, key, state, n),
            ).rowcount:
                continue
        due = now + 10
        try:
            if state == "accepted":
                status = poll(sid)
                result = (
                    "delivered"
                    if status in ("delivered", "read")
                    else (
                        "failed"
                        if status in ("failed", "undelivered", "canceled")
                        else "unknown" if now - created > 1800 else "accepted"
                    )
                )
            else:
                phone = current(
                    db, " FOR UPDATE" if dsn else "", t, id, actor, channel, created
                )
                if not phone:
                    result = "cancelled"
                elif now - created > 300:
                    result = "expired"
                else:
                    response = send(channel, phone)
                    sid = response.sid
                    result = "accepted"
        except Exception as exc:
            # Ambiguous send outcomes are never automatically duplicated.
            if state == "accepted":
                result = "accepted" if now - created <= 1800 else "unknown"
            elif getattr(exc, "status", None) == 429 and n < 3:
                result = "queued"
                due = now + 2 ** (n + 1)
            elif 400 <= int(getattr(exc, "status", 0) or 0) < 500:
                result = "failed"
            else:
                result = "unknown"
        with db() as q:
            q(
                "UPDATE deliveries SET status=?,sid=?,due=? WHERE id=? AND status='sending'",
                (result, sid, due, key),
            )


def cleanup(db, dsn):
    import monitoring

    with db() as q:
        keys = q("SELECT tenant,subject FROM live_rooms").fetchall()
        q("DELETE FROM deliveries WHERE created<?", (int(time.time()) - 30 * 86400,))
    for t, id in keys:
        with db() as q:
            try:
                s, r, x = monitoring.load(q, t, id, " FOR UPDATE" if dsn else "")
            except Exception:
                continue
            if not monitoring.shared(r):
                monitoring.clear(q, t, id)
                continue
            monitoring.prune(x, s, r, time.time())
            monitoring.save(q, t, id, x)


def install(app, db):
    if enabled():
        for name in [
            "TWILIO_ACCOUNT_SID",
            "TWILIO_AUTH_TOKEN",
            "SMS_FROM",
            "WA_FROM",
            "WA_TEMPLATE_SID",
        ]:
            if not os.getenv(name):
                raise RuntimeError(name + " required for family alerts")


if __name__ == "__main__":
    from integrations import beat
    from main import db, dsn

    last = 0
    while True:
        try:
            run(db, dsn)
            if time.monotonic() - last > 15:
                cleanup(db, dsn)
                beat(db, "alerts")
                last = time.monotonic()
        except Exception:
            logging.error("Family delivery loop unavailable")
        time.sleep(1)
