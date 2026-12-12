"""Three browser contexts, isolated fixture database and local OIDC signature verification."""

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
    import family

    subject = s["items"][0]["id"]
    main.change(
        "sample",
        "test",
        "confirm",
        dict(id=subject, date=str(main.today()), confirmation="TEST"),
    )
    main.change("sample", "test", "progress", dict(id=subject, stage="Arrived"))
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
            executable_path=os.getenv("CHROME_BIN"),
            args=[
                "--no-sandbox",
                "--allow-loopback-in-peer-connection",
                "--disable-features=WebRtcHideLocalIpsWithMdns",
                "--use-fake-device-for-media-stream",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
            ],
        )

        def open_role(role):
            assignment = (
                s["items"][0]["booking"]["carer"] if role == "caregiver" else subject
            )
            claims = dict(
                iss=main.issuer,
                sub=role,
                tenant="sample",
                exp=int(time.time()) + 300,
                aud=main.d.slug,
                assignment=assignment,
                resource_access={main.d.slug: dict(roles=[role])},
                phone_number_verified=True,
                phone_number="+12025550101",
            )
            page = browser.new_page(
                extra_http_headers={
                    "Authorization": "Bearer "
                    + jwt.encode(claims, key, algorithm="RS256")
                },
                viewport={"width": 1170, "height": 1080},
                permissions=["geolocation", "camera", "microphone"],
                geolocation=dict(latitude=6.5141, longitude=3.4122, accuracy=12),
            )
            page.set_default_timeout(17000)
            page.on("dialog", lambda dialog: dialog.accept())
            page.on("pageerror", lambda e: print("Page error", e))
            page.goto(url)
            page.wait_for_selector("#monitor")
            return page

        m = open_role("beneficiary")
        sp = open_role("sponsor")
        cg = open_role("caregiver")

        def click(page, k):
            page.click('[data-live="' + k + '"]')

        def see(page, txt):
            page.locator("#inside").get_by_text(txt, exact=False).first.wait_for()

        for k, title in [
            ("alerts", "Family alerts"),
            ("location", "Visit GPS"),
            ("video", "Video calls"),
            ("wearable", "Wearable readings"),
        ]:
            click(m, k)
            see(m, title + " · on")
        for k in ["SMS", "WhatsApp"]:
            click(sp, k)
            see(sp, k + " · on")
        m.evaluate(
            "receive({target:{value:new DataView(new Uint8Array([1,75,0]).buffer)}})"
        )
        see(sp, "75 bpm")
        m.evaluate("()=>{lastRead=0;return oximeter({target:{value:new DataView(new Uint8Array([0,97,0,75,0]).buffer)}})}")
        see(sp,"97 %")
        for code, unit, value in [("8310-5", "Cel", 36.7)]:

            import datetime

            obs = dict(
                resourceType="Observation",
                status="final",
                code=dict(coding=[dict(system="http://loinc.org", code=code)]),
                subject=dict(reference="Patient/" + subject),
                valueQuantity=dict(
                    value=value, system="http://unitsofmeasure.org", code=unit
                ),
                effectiveDateTime=datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat(),
            )
            m.evaluate("reading=>rpc({action:'observe',reading})", obs)
        see(sp, "36.7 °C")
        click(cg, "gps")
        see(sp, "6.5141")
        click(m, "sos")
        see(sp, "WhatsApp × 1 simulated")
        see(sp, "SMS × 1 simulated")
        if os.getenv("PREVIEW"):
            sp.screenshot(path=os.environ["PREVIEW"], full_page=True)
        click(sp, "ack")
        see(m, "Acknowledged at")
        print("Sensor, GPS and alert acknowledgement PASS", flush=True)
        click(sp, "call")
        click(m, "answer")
        m.wait_for_timeout(3400)
        for q in [sp, m]:
            print(
                q.evaluate(
                    "({error:document.getElementById('liveMessage').innerText,pc:peer?.connectionState,ice:peer?.iceConnectionState,signal:peer?.signalingState,local:peer?.localDescription?.sdp?.includes('a=candidate:'),remote:peer?.remoteDescription?.sdp?.includes('a=candidate:'),width:document.getElementById('them').videoWidth})"
                ),
                flush=True,
            )
        for pg in [sp, m]:
            pg.wait_for_function(
                "document.getElementById('them').videoWidth>0 && peer?.connectionState==='connected'"
            )
        print("Two-way WebRTC media PASS", flush=True)
        click(sp, "hangup")
        m.wait_for_function("document.getElementById('videos').hidden")
        click(cg, "stop")
        see(sp, "No recent location")
        click(m, "wearable")
        sp.get_by_text("75 bpm").wait_for(state="hidden")
        browser.close()
        print("Revocation PASS")
    http.shutdown()
