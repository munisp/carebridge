"""Disposable, local-only demonstration. All identities and subscription data are synthetic."""

import os, tempfile, threading, time
from werkzeug.serving import make_server


def demo():
    if (
        any(
            os.getenv(k)
            for k in (
                "OIDC_ISSUER",
                "DATABASE_URL",
                "STRIPE_KEY",
                "TWILIO_ACCOUNT_SID",
                "OPS_WEBHOOK",
                "MODEL_URL",
                "FHIR_TOKEN",
            )
        )
        or os.getenv("MODE", "demo") != "demo"
    ):
        raise SystemExit("Run in a clean development shell.")
    os.environ.update(FAMILY_ALERTS="simulation", ICE_SERVERS="[]", REVIEWED_RULES="{}")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["DB"] = tmp + "/demo.db"
        import main
        from flask import request, g, abort
        from unittest.mock import Mock
        from cryptography.hazmat.primitives.asymmetric import rsa
        import jwt

        s, _ = main.change("sandbox", "owner")
        subject = s["items"][0]["id"]
        with main.db() as q:
            q(
                "INSERT INTO contracts(ref,tenant,subject,plan,status,until_at) VALUES(?,?,?,?,?,?)",
                (
                    "demo",
                    "sandbox",
                    subject,
                    "Premium",
                    "paid",
                    int(time.time()) + 86400,
                ),
            )
        main.change(
            "sandbox",
            "owner",
            "confirm",
            dict(id=subject, date=str(main.today()), confirmation="DEMO"),
        )
        main.change("sandbox", "owner", "progress", dict(id=subject, stage="Arrived"))
        main.issuer = "https://demo.invalid"
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        main.jwt = jwt
        main.jwks = Mock()
        main.jwks.get_signing_key_from_jwt.return_value.key = key.public_key()
        roles = {8121: "beneficiary", 8122: "sponsor", 8123: "caregiver"}
        tokens = {}
        for port, role in roles.items():
            claims = dict(
                iss=main.issuer,
                sub=role,
                tenant="sandbox",
                exp=int(time.time()) + 14400,
                aud=main.d.slug,
                assignment=(
                    s["items"][0]["booking"]["carer"]
                    if role == "caregiver"
                    else subject
                ),
                resource_access={main.d.slug: dict(roles=[role])},
                phone_number_verified=True,
                phone_number="+12025550101",
            )
            tokens[port] = jwt.encode(claims, key, algorithm="RS256")
        main.access.token = lambda db: tokens[int(request.environ["SERVER_PORT"])]

        @main.app.before_request
        def local():
            if (
                request.host != "127.0.0.1:" + request.environ["SERVER_PORT"]
                or request.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                abort(403)

        @main.app.after_request
        def mark(response):
            if request.path == "/":
                response.direct_passthrough = False
                response.set_data(
                    response.get_data().replace(
                        b"<main>",
                        b"<main><p>Local simulation. Use fictional data only. No text messages will be sent.</p>",
                    )
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        servers = []
        try:
            for port, role in roles.items():
                server = make_server("127.0.0.1", port, main.app, threaded=True)
                servers.append(server)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                print(role, "http://127.0.0.1:" + str(port), flush=True)
            threading.Event().wait(14400)
        except KeyboardInterrupt:
            pass
        finally:
            for server in servers:
                server.shutdown()


if __name__ == "__main__":
    demo()
