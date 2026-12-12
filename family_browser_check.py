"""Two real browser contexts, isolated fixture database and local OIDC signature verification."""

import tempfile, os, threading, time
from unittest.mock import Mock
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

if os.getenv("DATABASE_URL") or os.getenv("OIDC_ISSUER") or os.getenv("OPS_WEBHOOK"):
    raise RuntimeError("Run this isolated browser check without deployment variables")
with tempfile.TemporaryDirectory() as tmp:
    os.environ["DB"] = tmp + "/family.db"
    import main

    s, _ = main.change("sample", "test")
    with main.db() as q:
        q(
            "INSERT INTO contracts(ref,tenant,subject,plan,status,until_at) VALUES(?,?,?,?,?,?)",
            (
                "sample",
                "sample",
                s["items"][0]["id"],
                "Premium",
                "paid",
                int(time.time()) + 86400,
            ),
        )
    main.issuer = "https://identity.invalid"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    main.jwt = jwt
    main.jwks = Mock()
    main.jwks.get_signing_key_from_jwt.return_value.key = key.public_key()
    http = make_server("127.0.0.1", 0, main.app, threaded=True)
    url = f"http://127.0.0.1:{http.server_port}/"
    threading.Thread(target=http.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.getenv("CHROME_BIN"), args=["--no-sandbox"]
        )

        def page(role):
            claims = dict(
                iss=main.issuer,
                sub=role,
                tenant="sample",
                exp=int(time.time()) + 240,
                aud=main.d.slug,
                assignment=s["items"][0]["id"],
                resource_access={main.d.slug: dict(roles=[role])},
            )
            page = browser.new_page(
                extra_http_headers={
                    "Authorization": "Bearer "
                    + jwt.encode(claims, key, algorithm="RS256")
                },
                viewport={"width": 1150, "height": 1040},
            )
            page.set_default_timeout(12000)
            page.goto(url)
            page.wait_for_selector(".family" if role=="sponsor" else ".row")
            return page

        sponsor = page("sponsor")
        member = page("beneficiary")
        sponsor.wait_for_selector("text=Background screening")
        assert "TEST-" not in sponsor.locator("body").inner_text()

        def act(action, val):
            member.click("[data-act=" + action + "]")
            member.select_option("dialog select", label=val)
            member.click("dialog .primary")
            member.wait_for_selector("dialog", state="hidden")

        act("pulse", "Please call me")
        sponsor.wait_for_selector("text=Please call me")
        if os.getenv("PREVIEW"):
            sponsor.screenshot(path=os.environ["PREVIEW"], full_page=True)
        act("unshare", "Stop")
        sponsor.wait_for_selector("text=Sharing is off")
        assert "Please call me" not in sponsor.locator("body").inner_text()
        assert "Demo caregiver" not in sponsor.locator("body").inner_text()
        print("Sponsor sync and withdrawal PASS")
        browser.close()
    http.shutdown()
