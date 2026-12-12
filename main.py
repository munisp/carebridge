import os, sqlite3, json, uuid, time, subprocess, datetime as dt
from pathlib import Path
from contextlib import contextmanager
from flask import Flask, request, jsonify, send_from_directory, abort
import domain as d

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
    q(
        "CREATE TABLE IF NOT EXISTS spaces (tenant TEXT PRIMARY KEY, rev INTEGER, body TEXT)"
    )
    q(
        "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, tenant TEXT, rev INTEGER, body TEXT, sent INTEGER DEFAULT 0)"
    )


def identity():
    if not issuer:
        return "sandbox", "operator", ["admin"]
    try:
        token = request.headers["Authorization"].split("Bearer ")[1]
        claims = jwt.decode(
            token,
            jwks.get_signing_key_from_jwt(token).key,
            algorithms=["RS256"],
            audience=d.slug,
            issuer=issuer,
            options={"require": ["exp", "sub", "tenant"]},
        )
        roles = claims["resource_access"][d.slug]["roles"]
        if not claims["tenant"] or not set(roles) & {"admin", "operator", "reader"}:
            abort(403)
        return claims["tenant"], claims["sub"], roles
    except Exception:
        abort(401)


def today():
    return dt.datetime.now(dt.timezone.utc).date()


def change(tenant, actor, action=None, p=None, rev=None, key=None):
    with db() as q:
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
            if key and key in s.get("keys", []):
                return s, n
            if rev is not None and rev != n:
                raise ValueError("Another update arrived. Refresh and retry.")
            if action == "tick":
                if not d.tick(s, today()):
                    return s, n
            else:
                d.apply(s, action, p, today())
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
                or not isinstance(data.get("fields"), dict)
                or not all(isinstance(v, str) for v in data["fields"].values())
            ):
                abort(400)
            if not set(roles) & {"operator", "admin"}:
                abort(403)
            if data["action"] in d.admin and "admin" not in roles:
                abort(403)
            args = [
                data["action"],
                data["fields"],
                int(data["rev"]),
                request.headers["Idempotency-Key"],
            ]
        s, n = change(tenant, actor, *args)
        return jsonify(
            **d.view(s, today()), rev=n, history=s.get("history", []), demo=not issuer
        )
    except (KeyError, IndexError, TypeError, ValueError, OverflowError) as e:
        return (
            jsonify(error=str(e) if isinstance(e, ValueError) else "Invalid request"),
            422,
        )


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


if __name__ == "__main__":
    import sys, threading

    if "sweep" in sys.argv:
        sweep()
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
