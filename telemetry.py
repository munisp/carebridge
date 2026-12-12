"""Gateway ingestion for a registered member device. No arbitrary patient routing."""

import os, time, hmac, hashlib, json
from flask import request, abort
import monitoring as live, alerts


def install(app, db, dsn):
    @app.post("/telemetry")
    def ingest():
        try:
            ts = request.headers.get("X-Sent-At", "")
            device = request.headers.get("X-Device", "")
            now = time.time()
            cfg = json.loads(os.environ.get("DEVICE_GATEWAYS", "{}")).get(device)
            if not cfg or len(cfg["key"]) < 32 or abs(int(ts) - now) > 60:
                abort(403)
            mac = hmac.new(
                cfg["key"].encode(),
                (ts + "." + device + ".").encode() + request.get_data(),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(mac, request.headers.get("X-Signature", "")):
                abort(403)
            t = cfg["tenant"]
            subject = cfg["member"]
            data = request.get_json()
            serial = data["sequence"]
            live.check(
                type(serial) == int
                and 0 < serial < 2**63
                and 1 <= len(data["readings"]) <= 60
            )
            with db() as q:
                s, r, x = live.load(q, t, subject, " FOR UPDATE" if dsn else "")
                if not live.shared(r) or not x.get("wearable"):
                    abort(403)
                if not q(
                    "UPDATE devices SET serial=?,seen=? WHERE device=? AND tenant=? AND subject=? AND serial<?",
                    (serial, int(now), device, t, subject, serial),
                ).rowcount:
                    abort(409)
                live.prune(x, s, r, now)
                count = 0
                for reading in data["readings"]:
                    live.check(reading.get("resourceType") == "Observation")
                    code = live.observation(x, reading, subject, now)
                    if not code:
                        continue
                    count += 1
                    if "alerts" in x.get("allowed", []) and live.trigger(
                        t, subject, x, code
                    ):
                        alerts.open_incident(q, t, subject, x, "Device rule", now)
                live.save(q, t, subject, x)
            return {"accepted": count}
        except (
            TypeError,
            ValueError,
            KeyError,
            IndexError,
            AttributeError,
            OverflowError,
        ):
            abort(422)
