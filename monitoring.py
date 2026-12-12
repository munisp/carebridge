"""Private, short-lived observations, visit position and two-party signaling."""

import datetime as dt, json, os, time, math, re, uuid
from flask import request, abort, g
import family, portal, alerts

METRICS = {
    "8867-4": ("Heart rate", "/min"),
    "59408-5": ("Oxygen saturation", "%"),
    "8310-5": ("Temperature", "Cel"),
    "9279-1": ("Respiratory rate", "/min"),
    "8480-6": ("Systolic", "mm[Hg]"),
    "8462-4": ("Diastolic", "mm[Hg]"),
}
ROLES = {"beneficiary", "caregiver", "sponsor"}


def init(q):
    q(
        "CREATE TABLE IF NOT EXISTS live_rooms (tenant TEXT,subject TEXT,body TEXT NOT NULL,PRIMARY KEY(tenant,subject))"
    )
    alerts.init(q)


def check(value, message="Invalid input"):
    if not value:
        raise ValueError(message)


def active_visit(s, r):
    b = r.get("booking") or {}
    return (
        family.assigned(s, r, family.today())
        and b.get("date") == str(family.today())
        and b.get("progress") in ("On the way", "Arrived", "Visit underway")
    )


def shared(r):
    a = r.get("sharing", {})
    day = str(family.today())
    return bool(
        r.get("consent")
        and r["state"] == "Active"
        and r["renew"] > day
        and a.get("until", "") >= day
        and a.get("sponsor") == r["sponsor"]
    )


def clear(q, t, id):
    q("DELETE FROM devices WHERE tenant=? AND subject=?", (t, id))
    q("DELETE FROM live_rooms WHERE tenant=? AND subject=?", (t, id))
    q(
        "UPDATE deliveries SET status='cancelled' WHERE tenant=? AND subject=? AND status='queued'",
        (t, id),
    )


def load(q, t, id, lock):
    row = q("SELECT body FROM spaces WHERE tenant=?" + lock, (t,)).fetchone()
    if not row:
        abort(404)
    s = json.loads(row[0])
    r = next((x for x in s["items"] if x["id"] == id), None)
    if not r:
        abort(404)
    raw = q(
        "SELECT body FROM live_rooms WHERE tenant=? AND subject=?" + lock, (t, id)
    ).fetchone()
    return s, r, json.loads(raw[0]) if raw else {}


def save(q, t, id, x):
    q(
        "INSERT INTO live_rooms VALUES(?,?,?) ON CONFLICT(tenant,subject) DO UPDATE SET body=excluded.body",
        (t, id, json.dumps(x)),
    )


def prune(x, s, r, now):
    if "gps" in x and (
        not active_visit(s, r)
        or x["gps"]["carer"] != r["booking"].get("carer")
        or x["gps"]["at"] < now - 90
    ):
        x.pop("gps")
    if "call" in x:
        c = x["call"]
        if c["end"] <= now or (c.get("answer") and min(c["beats"].values()) < now - 20):
            x.pop("call")
    for k, arr in list(x.get("vitals", {}).items()):
        x["vitals"][k] = [v for v in arr if v["at"] >= now - 3600]
        if not x["vitals"][k]:
            del x["vitals"][k]


def observation(x, p, id, now):
    check(x.get("wearable"), "Enable wearable sharing first")
    if p.get("resourceType") == "Observation":
        check(p["subject"]["reference"] == "Patient/" + id and p["status"] == "final")
        check(p["valueQuantity"]["system"] == "http://unitsofmeasure.org")
        coding = next(
            (c for c in p["code"]["coding"] if c["system"] == "http://loinc.org"), None
        )
        check(coding)
        code = coding["code"]
        unit = p["valueQuantity"]["code"]
        v = p["valueQuantity"]["value"]
        when = dt.datetime.fromisoformat(p["effectiveDateTime"].replace("Z", "+00:00"))
        check(when.tzinfo)
        stamp = when.timestamp()
        source = "FHIR"
    else:
        code = "59408-5" if "oxygen" in p else "8867-4"
        unit = METRICS[code][1]
        v = p["oxygen"] if "oxygen" in p else p["bpm"]
        stamp = p["at"]
        source = "Bluetooth"
    check(code in METRICS and METRICS[code][1] == unit, "Unknown metric or unit")
    check(
        type(stamp) in (float, int) and now - 120 <= stamp <= now + 5,
        "Reading is stale or from the future",
    )
    check(
        type(v) in (float, int)
        and math.isfinite(v)
        and 0 < v <= 65535
        and (unit != "%" or v <= 100)
    )
    arr = x.setdefault("vitals", {}).setdefault(code, [])
    if arr and arr[-1]["at"] == stamp and arr[-1]["value"] == v:
        return None
    check(not arr or stamp > arr[-1]["at"], "Out of order")
    arr.append(dict(at=stamp, value=v, source=source))
    del arr[:-60]
    return code


def trigger(t, id, x, code):
    # Disabled unless the deployment supplies a reviewed plan for this specific member.
    rules = json.loads(os.getenv("REVIEWED_RULES", "{}")).get(t, {}).get(id, {})
    rule = rules.get(code)
    if (
        not rule
        or not rule.get("review")
        or rule.get("until", "") < str(family.today())
    ):
        return False
    n = rule["samples"]
    arr = x["vitals"][code]
    check(type(n) == int and 2 <= n <= 60, "Check approved sampling policy")
    if len(arr) < n or arr[-1]["at"] - arr[-n]["at"] > rule["window_seconds"]:
        return False
    return any(
        all(test(v["value"], rule[k]) for v in arr[-n:])
        for k, test in [("below", lambda a, b: a < b), ("above", lambda a, b: a > b)]
        if k in rule
    )


def signal(x, p, who, actor, now):
    a = p["action"]
    c = x.get("call")
    if a == "offer":
        check(not c, "Another call is active")
        c = x["call"] = dict(
            id=uuid.uuid4().hex,
            caller=who,
            people={who: actor},
            beats={who: now},
            end=now + 60,
        )
    else:
        check(c and p["call"] == c["id"], "Call ended")
        if who in c["people"] and c["people"][who] != actor:
            abort(403)
        if a == "hangup":
            x.pop("call")
            return
        check(a == "answer" and who != c["caller"] and not c.get("answer"))
        c["people"][who] = actor
        c["beats"][who] = now
        c["end"] = now + 3600
    text = p["sdp"]
    check(isinstance(text, str) and text.startswith("v=0") and len(text) <= 65536)
    c[a] = text


def project(x, who, actor, visit, now):
    contact = x.get("recipients", {}).get(actor, {})
    out = dict(
        shared=True,
        visit=visit,
        wearable=bool(x.get("wearable")),
        allowed=x.get("allowed", []),
        channels=contact.get("channels", []),
        routeCount=len(x.get("recipients", {})),
        live=alerts.enabled(),
    )
    if who != "caregiver":
        out["readings"] = [
            dict(
                name=METRICS[k][0],
                unit=METRICS[k][1],
                **arr[-1],
                history=[z["value"] for z in arr[-20:]]
            )
            for k, arr in x.get("vitals", {}).items()
            if arr
        ]
        c = x.get("call")
        if c and c["people"].get(who, actor) == actor:
            # One beneficiary and one sponsor. The first sponsor to accept claims the call.
            c["beats"][who] = now
            out["call"] = {
                k: c[k] for k in ("id", "caller", "offer", "answer") if k in c
            }
    if "gps" in x:
        out["gps"] = {k: v for k, v in x["gps"].items() if k != "carer"}
    if x.get("incident"):
        out["incident"] = x["incident"]
    return out


def install(app, db, identity, dsn):
    lock = " FOR UPDATE" if dsn else ""
    alerts.install(app, db)

    @app.route("/live/<id>", methods=["GET", "POST"])
    def live(id):
        tenant, actor, roles = identity()
        if not set(roles) & ROLES:
            abort(403)
        who = portal.role(roles)
        now = time.time()
        if request.method == "POST" and not request.is_json:
            abort(415)
        p = request.json if request.method == "POST" else {}
        if not isinstance(p, dict):
            abort(400)
        try:
            with db() as q:
                s, r, x = load(q, tenant, id, lock)
                if not any(v["id"] == id for v in portal.scope(s, roles)):
                    abort(403)
                if not shared(r):
                    clear(q, tenant, id)
                    return dict(shared=False)
                prune(x, s, r, now)
                visit = active_visit(s, r)
                a = p.get("action")
                if a == "permissions" and who == "beneficiary":
                    allowed = p["allow"]
                    check(
                        isinstance(allowed, list)
                        and set(allowed) <= {"location", "alerts", "video"}
                    )
                    x["allowed"] = allowed
                    if "location" not in allowed:
                        x.pop("gps", None)
                    if "video" not in allowed:
                        x.pop("call", None)
                    if "alerts" not in allowed:
                        x.pop("recipients", None)
                        x.pop("incident", None)
                        alerts.cancel(q, tenant, id)
                elif a == "wearable" and who == "beneficiary":
                    x["wearable"] = p["enabled"] is True
                    if not x["wearable"]:
                        x.pop("vitals", None)
                        q(
                            "DELETE FROM devices WHERE tenant=? AND subject=?",
                            (tenant, id),
                        )
                elif a == "observe" and who == "beneficiary":
                    code = observation(x, p["reading"], id, now)
                    if (
                        code
                        and "alerts" in x.get("allowed", [])
                        and trigger(tenant, id, x, code)
                    ):
                        alerts.open_incident(q, tenant, id, x, "Device rule", now)
                elif a == "gpsOff" and who == "caregiver":
                    x.pop("gps", None)
                elif a == "gps" and who == "caregiver":
                    check(
                        visit
                        and "location" in x.get("allowed", [])
                        and p.get("consent") is True,
                        "No active authorized visit",
                    )
                    lat, lon, acc, at = [p[k] for k in ("lat", "lon", "accuracy", "at")]
                    check(
                        all(
                            type(v) in (int, float) and math.isfinite(v)
                            for v in [lat, lon, acc, at]
                        )
                    )
                    check(
                        abs(lat) <= 90
                        and abs(lon) <= 180
                        and 0 <= acc <= 100000
                        and now - 60 <= at <= now + 5
                    )
                    x["gps"] = dict(
                        lat=round(lat, 5),
                        lon=round(lon, 5),
                        accuracy=round(acc),
                        at=at,
                        carer=g.assignment,
                    )
                elif a in ("offer", "answer", "hangup") and who != "caregiver":
                    check("video" in x.get("allowed", []))
                    signal(x, p, who, actor, now)
                elif a == "subscribe" and who == "sponsor":
                    check("alerts" in x.get("allowed", []))
                    alerts.enroll(q, tenant, id, x, actor, p, g.phone)
                elif a == "sos" and (
                    who == "beneficiary" or (who == "caregiver" and visit)
                ):
                    check(
                        "alerts" in x.get("allowed", []),
                        "Family alerts are not enabled",
                    )
                    alerts.open_incident(q, tenant, id, x, "Help requested", now)
                elif a == "ack" and who == "sponsor":
                    check(x.get("incident") and x["incident"]["id"] == p["incident"])
                    x["incident"]["ack"] = now
                elif a is not None:
                    abort(403)
                out = project(x, who, actor, visit, now)
                if out.get("incident"):
                    out["delivery"] = alerts.summary(q, out["incident"]["id"])
                if "video" in out["allowed"] and who != "caregiver":
                    out["ice"] = json.loads(os.getenv("ICE_SERVERS", "[]"))
                if who == "sponsor":
                    out["verified"] = bool(g.phone)
                save(q, tenant, id, x)
                return out
        except (
            ValueError,
            IndexError,
            TypeError,
            AttributeError,
            KeyError,
            OverflowError,
        ) as e:
            return {
                "error": (
                    str(e)
                    if type(e) == ValueError and len(str(e)) < 80
                    else "Invalid update"
                )
            }, 422
