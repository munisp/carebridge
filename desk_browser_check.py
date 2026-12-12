"""Synthetic, isolated desk interaction on desktop and mobile Chromium."""

import os, tempfile, threading
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

if any(os.getenv(k) for k in ("DATABASE_URL", "OIDC_ISSUER", "OPS_WEBHOOK")):
    raise RuntimeError("Isolated checks only")
with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    os.environ["DB"] = tmp + "/demo.db"
    import main

    server = make_server("127.0.0.1", 0, main.app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME_BIN"), args=["--no-sandbox"]
    )
    for width in [1280, 390]:
        page = browser.new_page(viewport=dict(width=width, height=850))
        page.set_default_timeout(4500)
        page.goto("http://127.0.0.1:" + str(server.server_port) + "/")
        page.click("a[href='/desk.html']")
        page.click("#connections summary")
        page.locator("#services", has_text="No outbound integration enabled").wait_for()
        page.select_option("#task", "note")
        page.select_option("select[name=category]", "Referral")
        page.fill("textarea[name=note]", "Synthetic referral " + str(width))
        page.click("#submit")
        page.wait_for_selector("#msg:has-text('Saved')")
        page.reload()
        page.locator("#records summary", has_text="Note").first.click()
        page.locator("#records", has_text="Synthetic referral " + str(width)).wait_for()
        page.locator("#tabs button", has_text="Family").click()
        page.select_option("#task", "pledge")
        page.fill("input[name=payer]", "sibling" + str(width))
        page.fill("input[name=country]", "US")
        page.fill("input[name=share_percent]", "20")
        page.click("#submit")
        page.wait_for_selector("#msg:has-text('Saved')")
        page.locator("#tabs button", has_text="Oversight").click()
        page.select_option("#task", "hold_transfers")
        page.fill("input[name=reason]", "Review payment")
        page.click("#submit")
        page.locator("#work button", has_text="Lift hold").click()
        assert page.locator("select[name=hold]").input_value()
        page.fill("input[name=review]", "Verified")
        page.click("#submit")
        page.wait_for_selector("#work:has-text('No outstanding reviews')")
        page.click("#past")
        page.wait_for_selector("#work:has-text('Lift hold')")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.locator("#tabs button", has_text="Living").click()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.close()
    browser.close()
    server.shutdown()
    print("Desk passed at both widths")
