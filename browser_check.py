import os, subprocess, tempfile, time
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.getenv("CHROME_BIN"), args=["--no-sandbox"]
    )
    for d, port in [(".", 8113)]:
        with tempfile.TemporaryDirectory() as tmp:
            api = subprocess.Popen(
                [
                    __import__("sys").executable,
                    "-m",
                    "gunicorn",
                    "--no-control-socket",
                    "-b",
                    "127.0.0.1:8099",
                    "main:app",
                ],
                cwd=d,
                env=dict(os.environ, DB=tmp + "/trial.db"),
            )
            gate = subprocess.Popen(["./gateway"], cwd=d)
            try:
                time.sleep(1)
                page = b.new_page()
                page.set_default_timeout(3000)
                page.goto("http://127.0.0.1:" + str(port))
                page.wait_for_selector(".row")

                def act(k, *values):
                    page.click("[data-act=" + k + "]")
                    for el, x in zip(
                        page.locator("dialog label :is(input,textarea,select)").all(),
                        values,
                    ):
                        if el.evaluate("e=>e.tagName") == "SELECT":
                            el.select_option(label=x)
                        else:
                            el.fill(x)
                    page.click("dialog .primary")
                    page.wait_for_selector("dialog", state="hidden")

                import datetime

                act(
                    "confirm",
                    __import__("family").today().isoformat(),
                    "CONFIRM",
                )
                assert "Sample review" in page.locator(".family").inner_text()
                act("progress", "Arrived")
                assert "Arrived" in page.locator(".family").inner_text()
                act("pulse", "Please call me")
                assert "Please call me" in page.locator(".family").inner_text()
                act("unshare", "Stop")
                assert "Sharing is off" in page.locator(".family").inner_text()
                act("complete", "R1")
                act("refund", "REFUND1")
                assert "Cancelled" in page.locator("#rows").inner_text()
                page.click("#jobs")
                page.wait_for_selector("text=Agent queue")
                page.click("#plans")
                page.wait_for_selector("text=payment processor disconnected")
                print(d, "PASS", flush=True)
                page.close()
            finally:
                gate.terminate()
                api.terminate()
                api.wait()
                gate.wait()
    b.close()
