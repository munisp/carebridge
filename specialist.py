from domain import prompt
import requests, os, re


def tasks(s, t):
    for r in s["items"]:
        if r["state"] == "Cancelled":
            continue
        action = prompt(r, t) or {
            "Consent needed": "Wait for beneficiary authorization. Do not disclose details.",
            "Payment due": "Wait for verified processor confirmation.",
            "Active": (
                "Check availability and confirm the appointment."
                if r["booking"]
                else "Check for new service requests."
            ),
        }.get(r["state"], "Review renewal.")
        yield r["id"], "Coordination", dict(
            stage=r["state"], booked=bool(r["booking"]), next=action
        )


def fetch(p):
    code = p["source"]
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,64}", code):
        raise ValueError("Invalid schedule id")
    res = requests.get(
        os.environ["FHIR_URL"].rstrip("/") + "/Slot",
        params={"schedule": "Schedule/" + code, "status": "free", "_count": 25},
        headers={
            "Authorization": "Bearer " + os.environ["FHIR_TOKEN"],
            "Accept": "application/fhir+json",
        },
        timeout=10,
        allow_redirects=False,
    )
    res.raise_for_status()
    slots = [i["resource"] for i in res.json().get("entry", [])]
    return [
        x["start"]
        for x in slots
        if x.get("resourceType") == "Slot"
        and x.get("status") == "free"
        and x["schedule"]["reference"] == "Schedule/" + code
    ][:25]


def merge(s, p, data, t):
    r = next((x for x in s["items"] if x["id"] == p["id"]), None)
    if not r or r["state"] != "Active" or not r.get("consent") or not r["booking"]:
        raise ValueError("Select an active family with an open booking")
    r["slots"] = data
