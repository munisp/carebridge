import os, sqlite3, json, uuid, time, subprocess, datetime as dt
from pathlib import Path
from contextlib import contextmanager
from flask import Flask, request, jsonify, send_from_directory, abort
import domain as d
import integrations
import ops, automation, logistics, telemetry, oversight
import portal, family, monitoring, care
from flask import g
import access, billing, agents, specialist, requests

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 3000000
dsn = os.getenv("DATABASE_URL")
issuer = os.getenv("OIDC_ISSUER")
if issuer:
    import jwt

    jwks = jwt.PyJWKClient(issuer + "/protocol/openid-connect/certs")
if os.getenv("MODE", "demo") != "demo" and not (issuer and dsn):
    raise RuntimeError("Set OIDC_ISSUER and DATABASE_URL")


@contextmanager
def db():
    if dsn:
        import psycopg

        c = psycopg.connect(dsn)
    else:
        c = sqlite3.connect(os.getenv("DB", "local.db"), timeout=10)
        c.execute("BEGIN IMMEDIATE")
    try:
        yield lambda q, p=(): c.execute(q.replace("?", "%s") if dsn else q, p)
        c.commit()
    except:
        c.rollback()
        raise
    finally:
        c.close()


with db() as q:
    if dsn:
        q("SELECT pg_advisory_xact_lock(487701)")
    monitoring.init(q)
    logistics.init(q)
    oversight.init(q)
    access.init(q)
    ops.init(q)
    billing.init(q)
    agents.init(q)
    q(
        "CREATE TABLE IF NOT EXISTS spaces (tenant TEXT PRIMARY KEY, rev INTEGER, body TEXT)"
    )
    q(
        "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, tenant TEXT, rev INTEGER, body TEXT, sent INTEGER DEFAULT 0)"
    )

    integrations.init(q)


@app.before_request
def local_demo():
    if not issuer and (
        request.host.split(":")[0] not in ("localhost", "127.0.0.1")
        or request.headers.get("Sec-Fetch-Site") == "cross-site"
    ):
        abort(403)


def identity():
    if not issuer:
        return "sandbox", "operator", ["admin"]
    try:
        token = access.token(db)
        claims = jwt.decode(
            token,
            jwks.get_signing_key_from_jwt(token).key,
            algorithms=["RS256"],
            audience=d.slug,
            issuer=issuer,
            options={"require": ["exp", "sub", "tenant"]},
        )
        g.phone = (
            claims.get("phone_number")
            if claims.get("phone_number_verified") is True
            else None
        )
        roles = claims["resource_access"][d.slug]["roles"]
        if "facility" in roles:
            if request.path != "/desk" or set(roles) != {"facility"}:
                abort(403)
            g.assignment = claims["assignment"]
            if not isinstance(g.assignment, str) or not g.assignment:
                abort(403)
            return claims["tenant"], claims["sub"], roles
        if set(roles) & portal.external:
            if set(roles) & {"admin", "operator", "reader"}:
                abort(403)
            g.assignment = claims["assignment"]
            if not isinstance(g.assignment, str) or not g.assignment:
                abort(403)
        if (
            not isinstance(claims["tenant"], str)
            or not claims["tenant"]
            or not set(roles) & ({"admin", "operator", "reader"} | portal.external)
        ):
            abort(403)
        return claims["tenant"], claims["sub"], roles
    except Exception:
        abort(401)


access.install(app, db, issuer)
telemetry.install(app, db, dsn)
ops.install(app, identity, db)
billing.install(app, db, identity, dsn)
monitoring.install(app, db, identity, dsn)


def staff():
    info = identity()
    if set(info[2]) & portal.external:
        abort(403)
    return info


agents.install(app, db, staff)
if os.getenv("MODE") == "deployed" and (
    not os.getenv("STRIPE_KEY")
    or not os.getenv("PUBLIC_URL", "").startswith("https://")
):
    raise RuntimeError("Deployed mode requires billing and public HTTPS origin")
if os.getenv("MODE") == "deployed" or os.getenv("BILLING_MODE") == "live":
    import preflight

    errors = preflight.inspect(os.environ, billing.PLANS)
    if errors:
        raise RuntimeError(", ".join(errors))
if os.getenv("STRIPE_KEY"):
    live = os.getenv("BILLING_MODE") == "live"
    if (
        not issuer
        or not os.getenv("STRIPE_WEBHOOK")
        or not os.environ["STRIPE_KEY"].startswith("sk_live_" if live else "sk_test_")
    ):
        raise RuntimeError(
            "Use authenticated deployment with matching processor environment"
        )
    for plan in billing.PLANS:
        billing.price(plan)


@app.get("/ready")
def ready():
    with db() as q:
        q("SELECT 1")
    return {"ok": True}


def today():
    return family.today()


def change(tenant, actor, action=None, p=None, rev=None, key=None, roles=()):
    with db() as q:
        if not q("SELECT 1 FROM spaces WHERE tenant=?", (tenant,)).fetchone():
            q(
                "INSERT INTO spaces VALUES (?,0,?) ON CONFLICT DO NOTHING",
                (tenant, json.dumps(d.seed(today()) if not issuer else d.blank())),
            )
        n, raw = q(
            "SELECT rev,body FROM spaces WHERE tenant=?"
            + (" FOR UPDATE" if dsn else ""),
            (tenant,),
        ).fetchone()
        s = json.loads(raw)
        if action:
            if not action.startswith("desk.") and set(roles) & portal.external:
                portal.permit(s, roles, action, p)
            if key and key in s.get("keys", []):
                return s, n
            if rev is not None and rev != n:
                raise ValueError("Another update arrived. Refresh and retry.")
            if action.startswith("desk."):
                kind = action[5:]
                if not issuer and kind in (
                    "import",
                    "export",
                    "composition",
                    "verify_payment",
                ):
                    raise ValueError(
                        "Use an authenticated partner sandbox for remote requests"
                    )
                if (
                    issuer
                    and kind
                    in (
                        "cover",
                        "arrive",
                        "finish",
                        "admit",
                        "plan",
                        "export",
                        "import",
                        "document",
                    )
                    and not billing.valid(
                        q,
                        tenant,
                        next(
                            (
                                x.get("parent", x["id"])
                                for x in s["items"]
                                if x["id"] == p["id"]
                            ),
                            p["id"],
                        ),
                    )
                ):
                    abort(402)
                if (
                    kind == "cover"
                    and q(
                        "SELECT 1 FROM contracts WHERE tenant=? AND subject=?",
                        (tenant, p["dependent"]),
                    ).fetchone()
                ):
                    raise ValueError(
                        "Review existing billing contract before linking household"
                    )
                who = care.role(roles, not issuer)
                if not automation.authorized(kind, roles, bool(issuer)):
                    abort(403)
                if (
                    who != "demo"
                    and kind in care.forms
                    and who not in care.forms[kind]["roles"]
                ):
                    abort(403)
                subject = oversight.gate(q, tenant, s, kind, p, actor, who == "demo")
                if kind in oversight.ACTIONS:
                    subject = oversight.apply(q, tenant, s, kind, p, actor, who)
                elif kind in automation.forms:
                    if issuer and kind == "reserve_slot":
                        member = automation.lookup(s["items"], p["id"])
                        if not billing.valid(
                            q, tenant, member.get("parent", member["id"])
                        ):
                            abort(402)
                    automation.apply(q, tenant, s, kind, p, today(), actor, who)
                else:
                    automation.gate(s, kind, p, today())
                    if kind == "authorize" and any(
                        x["member"] == p["id"] for x in logistics.open_cases(q, tenant)
                    ):
                        raise ValueError("Responder handoff required")
                    care.apply(s, kind, p, today(), tenant, actor, who)
                    if kind == "incident" and p["severity"] == "Critical":
                        logistics.incident(
                            q,
                            tenant,
                            p["id"],
                            uuid.uuid4().hex,
                            "Critical incident",
                            time.time(),
                        )
                    if kind in ("stop_exchange", "allow_exchange", "plan", "authorize"):
                        m = automation.lookup(s["items"], p["id"])
                        c = m["care"]
                        if kind in ("stop_exchange", "allow_exchange"):
                            c.pop("sync", None)
                        elif kind == "plan" and c.get("governance"):
                            c["governance"]["state"] = "Draft"
                        elif kind == "authorize":
                            c.pop("request", None)
                            visit = m["visits"][-1]
                            for v in s["providers"]:
                                for slot in v.get("carer", {}).get("slots", []):
                                    if slot["id"] == visit.get("slot_id"):
                                        slot["used"] = True
                if (
                    kind in automation.privileges
                    or kind in oversight.ACTIONS
                    or kind
                    in (
                        "sign_plan",
                        "screen",
                        "certify",
                        "score",
                        "incident",
                        "critical_visit",
                        "confirm_visit",
                        "publish",
                    )
                ):
                    oversight.record(
                        q,
                        tenant,
                        s,
                        kind,
                        p,
                        actor,
                        subject,
                        n + 1,
                        (
                            "demo"
                            if who == "demo"
                            else automation.privileges.get(kind, who)
                        ),
                    )
            elif action == "tick":
                reconciled = billing.reconcile(q, s, tenant, today())
                updated = automation.consume(q, tenant, s, today())
                expired = d.tick(s, today())
                before = json.dumps(s)
                automation.advance(q, tenant, s, today())
                if not (expired or updated or reconciled or json.dumps(s) != before):
                    agents.schedule(q, tenant, s, today())
                    return s, n
            else:
                if action == "connector":
                    specialist.merge(s, p, p["_external"], today())
                else:
                    if (
                        issuer
                        and d.slug == "carebridge-africa"
                        and action in ("settle", "refund")
                    ):
                        abort(403)
                    if (
                        issuer
                        and d.slug == "carebridge-africa"
                        and action
                        in (
                            "request",
                            "confirm",
                            "complete",
                            "progress",
                            "share",
                            "pulse",
                        )
                        and not billing.valid(
                            q,
                            tenant,
                            next(
                                (
                                    x.get("parent", x["id"])
                                    for x in s["items"]
                                    if x["id"] == p["id"]
                                ),
                                p["id"],
                            ),
                        )
                    ):
                        abort(app.response_class("Payment required", status=402))
                    if issuer and action in ["approve", "review", "sign"]:
                        row = next(
                            (r for r in s["items"] if r["id"] == p.get("id")), {}
                        )
                        if actor in row.get("authors", []):
                            abort(403)
                    if action == "complete" and (
                        issuer
                        or any(
                            (x.get("booking") or {}).get("evv")
                            for x in s["items"]
                            if x["id"] == p.get("id")
                        )
                    ):
                        raise ValueError("Use Care desk for visit verification")
                    d.apply(s, action, p, today())
                    if action in ("share", "unshare", "cancel", "refund", "settle"):
                        monitoring.clear(q, tenant, p["id"])
                    if action == "cancel":
                        q(
                            "UPDATE contracts SET status='stop_requested',url=NULL WHERE tenant=? AND subject=? AND status!='cancelled'",
                            (tenant, p["id"]),
                        )
                    if action in ["prepare", "evidence"]:
                        row = next(r for r in s["items"] if r["id"] == p["id"])
                        if actor not in row.setdefault("authors", []):
                            row["authors"].append(actor)
            d.sync_household(s)
            if action != "tick":
                automation.advance(q, tenant, s, today())
            if action in (
                "cancel",
                "refund",
                "desk.critical_visit",
                "desk.screen",
                "desk.withdraw_slot",
                "desk.authorize",
                "desk.incident",
                "desk.score",
                "tick",
                "suspend",
                "vet",
                "complete",
                "progress",
                "reassign",
                "request",
                "confirm",
            ):
                for member in s["items"]:
                    if not monitoring.shared(member):
                        monitoring.clear(q, tenant, member["id"])
                    elif not monitoring.active_visit(s, member):
                        raw = q(
                            "SELECT body FROM live_rooms WHERE tenant=? AND subject=?",
                            (tenant, member["id"]),
                        ).fetchone()
                        if raw:
                            room = json.loads(raw[0])
                            room.pop("gps", None)
                            monitoring.save(q, tenant, member["id"], room)
            agents.schedule(q, tenant, s, today())
            n += 1
            event = dict(
                id=uuid.uuid4().hex,
                at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                action=action,
                actor=actor,
                ref=(
                    s["items"][-1]["id"]
                    if action == "new"
                    else p.get("id", "") if p else ""
                ),
                rev=n,
            )
            ops.notify(q, event)
            s["history"] = ([event] + s.get("history", []))[:100]
            s["keys"] = ([key] + s.get("keys", []))[:500]
            q(
                "UPDATE spaces SET rev=?,body=? WHERE tenant=?",
                (n, json.dumps(s), tenant),
            )
            q(
                "INSERT INTO events(id,tenant,rev,body) VALUES(?,?,?,?)",
                (event["id"], tenant, n, json.dumps(event)),
            )
            integrations.stage(q, tenant, event["id"], n)
        return s, n


@app.route("/api", methods=["GET", "POST"])
def api():
    tenant, actor, roles = identity()
    try:
        args = []
        if request.method == "POST":
            if not issuer and (
                request.host.split(":")[0] not in ("127.0.0.1", "localhost")
                or request.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                abort(403)
            if not request.is_json or not request.headers.get("Idempotency-Key"):
                abort(400)
            data = request.json
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("action"), str)
                or not isinstance(data.get("fields"), dict)
                or not all(isinstance(v, str) for v in data["fields"].values())
            ):
                abort(400)
            if data["action"].startswith("desk."):
                abort(403)
            if set(roles) & portal.external:
                if data["action"] not in (
                    "consent",
                    "request",
                    "confirm",
                    "cancel",
                    "share",
                    "unshare",
                    "pulse",
                    "progress",
                ):
                    abort(403)
            elif issuer and data["action"] in ("share", "pulse", "progress"):
                abort(403)
            elif not set(roles) & {"operator", "admin"}:
                abort(403)
            if (
                data["action"] in d.admin
                and "admin" not in roles
                and "beneficiary" not in roles
            ):
                abort(403)
            if (
                not isinstance(data["action"], str)
                or not data["action"]
                or data["action"] == "tick"
            ):
                abort(400)
            if (
                os.getenv("REQUIRE_PAYMENT", "1" if issuer else "0") == "1"
                and not billing.CARE
            ):
                with db() as q:
                    if not billing.valid(q, tenant):
                        abort(app.response_class("Payment required", status=402))
            if data["action"] == "connector":
                if "admin" not in roles:
                    abort(403)
                if d.slug != "govwiniq" and os.getenv("FHIR_TENANT") != tenant:
                    abort(403)
                try:
                    data["fields"]["_external"] = specialist.fetch(data["fields"])
                except (requests.RequestException, KeyError):
                    return {
                        "error": "Connector unavailable or incomplete configuration"
                    }, 503
            args = [
                data["action"],
                data["fields"],
                int(data["rev"]),
                request.headers["Idempotency-Key"],
            ]
        s, n = change(tenant, actor, *args, roles=roles)
        if set(roles) & portal.external:
            return jsonify(**portal.view(s, roles), rev=n, history=[], demo=False)
        return jsonify(
            **display(s), rev=n, history=s.get("history", []), demo=not issuer
        )
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as e:
        return (
            jsonify(error=str(e) if isinstance(e, ValueError) else "Invalid request"),
            422,
        )


def display(s):
    out = d.view(s, today())
    if billing.CARE:
        for row in out["rows"]:
            if issuer:
                row["actions"] = [
                    a
                    for a in row["actions"]
                    if a not in ("settle", "refund", "complete")
                ]
            member = next((r for r in s["items"] if r["id"] == row["id"]), None)
            if member:
                if member.get("booking") and not family.assigned(s, member, today()):
                    row["detail"] += "\nCaregiver clearance required. Visit on hold."
                    row["urgent"] = True
                    row["actions"].append("reassign")
                if not issuer and member["state"] == "Active":
                    row["actions"] += [
                        "pulse",
                        (
                            "unshare"
                            if family.project(s, member, today())["shared"]
                            else "share"
                        ),
                    ]
                    if member.get("booking"):
                        row["actions"].append("progress")
                    row["family"] = family.project(s, member, today())
                if member.get("feed"):
                    row["detail"] += "\nLatest update • " + member["feed"][-1]["label"]
            else:
                v = next(v for v in s["providers"] if v["id"] == row["id"])
                if v["state"] == "Verified":
                    row["actions"].append("vet")
                    if v.get("carer", {}).get("approved"):
                        row["actions"].append("suspend")
                    row["detail"] += "\n" + (
                        "Caregiver vetted"
                        if family.active(v, today())
                        else "Caregiver not cleared"
                    )
                    if v.get("carer"):
                        row["detail"] += (
                            " • "
                            + v["carer"]["name"]
                            + " • "
                            + v["carer"]["id"]
                            + " • review expires "
                            + v["carer"]["expires"]
                        )
            if member and member.get("booking") and member.get("slots"):
                row["detail"] += "\nAvailable (verify before booking)\n" + "\n".join(
                    member["slots"]
                )
    return out


@app.route("/desk", methods=["GET", "POST"])
def desk():
    tenant, actor, roles = identity()
    who = care.role(roles, not issuer)
    try:
        args = []
        if request.method == "POST":
            if not issuer and (
                request.host.split(":")[0] not in ("localhost", "127.0.0.1")
                or request.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                abort(403)
            key = request.headers.get("Idempotency-Key")
            data = request.get_json()
            if (
                not key
                or len(key) > 100
                or not isinstance(data, dict)
                or not isinstance(data.get("fields"), dict)
                or not all(isinstance(x, str) for x in data["fields"].values())
            ):
                abort(400)
            args = [
                "desk." + data["action"],
                data["fields"],
                int(data["rev"]),
                actor + ":" + key,
            ]
        s, n = change(tenant, actor, *args, roles=roles)
        view = care.project(s, who, actor, today())
        view["forms"] = {
            k: v
            for k, v in view["forms"].items()
            if automation.authorized(k, roles, bool(issuer))
        }
        with db() as q:
            return jsonify(
                **oversight.board(
                    q, tenant, s, actor, automation.decorate(q, tenant, s, view)
                ),
                rev=n
            )
    except requests.RequestException:
        return {"error": "Partner exchange unavailable"}, 502
    except (
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
        OverflowError,
        OSError,
    ) as e:
        return {
            "error": (
                str(e)
                if type(e) == ValueError
                else "Check prerequisites, input and connector settings"
            )
        }, 422


@app.get("/response-board")
def response_board():
    tenant, actor, roles = identity()
    if "admin" not in roles:
        abort(403)
    with db() as q:
        return jsonify(cases=logistics.open_cases(q, tenant))


@app.get("/integration-status")
def integration_status():
    tenant, actor, roles = identity()
    if "admin" not in roles:
        abort(403)
    with db() as q:
        return jsonify(
            **integrations.status(q, tenant),
            can_retry=bool(issuer and "operations_reviewer" in roles)
        )


@app.post("/integration-retry")
def integration_retry():
    tenant, actor, roles = identity()
    if not issuer or not {"admin", "operations_reviewer"} <= set(roles):
        abort(403)
    p = request.get_json()
    if not isinstance(p, dict) or not all(
        isinstance(p.get(k), str) and p[k].strip() and len(p[k]) <= 150
        for k in ("destination", "source", "ticket")
    ):
        abort(400)
    with db() as q:
        if not integrations.retry(
            q, tenant, p["destination"], p["source"], actor, p["ticket"]
        ):
            abort(409)
    return {"queued": True}


@app.get("/health")
def health():
    return {"name": d.slug, "ready": True}


@app.get("/")
@app.get("/<name>")
def staticfile(name="index.html"):
    return send_from_directory("web", name)


def sweep():
    with db() as q:
        tenants = q("SELECT tenant FROM spaces").fetchall()
    for (tenant,) in tenants:
        change(tenant, "scheduler", "tick", {})
    if not issuer:
        if os.getenv("SIMULATE_OPERATIONS") == "yes":
            from simulation import process

            for urgent in (True, False):
                logistics.work(db, dsn, handler=process, only="sandbox", urgent=urgent)
            change("sandbox", "simulator", "tick", {})
    elif os.getenv("PARTNER_WORKER") != "dedicated":
        logistics.work(db, dsn)
    agents.work(db, 5)
    ops.drain(db)
    billing.stop_renewals(db)


if __name__ == "__main__":
    import sys, threading

    if "sweep" in sys.argv:
        sweep()
        integrations.beat(db, "cron")
        if integrations.targets() and os.getenv("OUTBOX_MODE") != "dedicated":
            integrations.publish()
    else:

        def loop():
            while True:
                time.sleep(30)
                try:
                    sweep()
                except Exception:
                    app.logger.exception("Sweep failed")

        threading.Thread(target=loop, daemon=True).start()
        app.run(host="127.0.0.1", port=int(os.getenv("PORT", "8113")), threaded=True)
