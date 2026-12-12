"""Explicit, patient-bound FHIR R4 exchange. Network destinations come from deployment config."""

import os, re, time, uuid, json
from urllib.parse import urlencode, urljoin, urlsplit
import jwt, requests
from common import require, uid

types = "Patient Condition Observation DiagnosticReport MedicationRequest MedicationAdministration Appointment CarePlan Encounter AllergyIntolerance DocumentReference Claim Consent ServiceRequest".split()


def check(resource, patient):
    require(
        isinstance(resource, dict) and resource.get("resourceType") in types,
        "Unsupported resource",
    )
    kind = resource["resourceType"]
    target = "Patient/" + patient
    if kind == "Patient":
        ok = resource.get("id") == patient
    elif kind == "Appointment":
        refs = [
            p.get("actor", {}).get("reference", "")
            for p in resource.get("participant", [])
        ]
        ok = target in refs and all(
            not x.startswith("Patient/") or x == target for x in refs
        )
    else:
        key = (
            "patient"
            if kind in ("AllergyIntolerance", "Claim", "Consent")
            else "subject"
        )
        ok = resource.get(key, {}).get("reference") == target
    require(ok, "Resource is not bound to this patient")
    require(not resource.get("contained"), "Resolve contained records before exchange")
    return kind


def http(method, url, **kwargs):
    require(url.startswith("https://"), "HTTPS required")
    r = requests.request(method, url, timeout=8, allow_redirects=False, **kwargs)
    require(r.status_code in (200, 201), "Exchange declined by partner")
    return r.json() if r.content else {}


def headers(base):
    e = os.environ
    if e.get("SMART_CLIENT_ID"):
        endpoint = e["SMART_TOKEN_URL"]
        meta = http("GET", base + "/.well-known/smart-configuration")
        require(endpoint == meta["token_endpoint"], "SMART endpoint mismatch")
        client = e["SMART_CLIENT_ID"]
        with open(e["SMART_KEY_FILE"]) as f:
            proof = jwt.encode(
                dict(
                    iss=client,
                    sub=client,
                    aud=endpoint,
                    jti=uuid.uuid4().hex,
                    exp=int(time.time()) + 240,
                ),
                f.read(),
                algorithm="RS384",
                headers={"kid": e["SMART_KEY_ID"]},
            )
        token = http(
            "POST",
            endpoint,
            data=dict(
                grant_type="client_credentials",
                scope=e["SMART_SCOPES"],
                client_assertion=proof,
                client_assertion_type="urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            ),
        )["access_token"]
    else:
        token = e["FHIR_TOKEN"]
    return {"Authorization": "Bearer " + token, "Accept": "application/fhir+json"}


def run(c, a, p, tenant, actor):
    patient = c["patient"]
    require(
        re.fullmatch("[a-zA-Z0-9.-]{1,64}", patient) and patient not in (".", ".."),
        "Invalid patient id",
    )
    records = c.setdefault("records", [])
    if a == "document":
        resource = json.loads(p["FHIR_JSON"])
        kind = check(resource, patient)
        records.append(
            dict(id=uid(), kind=kind, source="local", author=actor, body=resource)
        )
        return
    require(os.getenv("FHIR_TENANT") == tenant, "Configure a tenant-specific connector")
    base = os.environ["FHIR_URL"].rstrip("/")
    h = headers(base)
    if a == "import":
        kind = p["resource"]
        if kind == "Patient":
            entries = [http("GET", base + "/Patient/" + patient, headers=h)]
        else:
            bundle = http(
                "GET",
                base + "/" + kind,
                params={"patient": patient, "_count": 50},
                headers=h,
            )
            entries = []
            seen = set()
            while True:
                require(
                    bundle.get("resourceType") == "Bundle", "Expected a search bundle"
                )
                entries.extend(e["resource"] for e in bundle.get("entry", []))
                require(len(entries) <= 250, "Narrow partner export to 250 records")
                links = [
                    l["url"] for l in bundle.get("link", []) if l["relation"] == "next"
                ]
                if not links:
                    break
                url = urljoin(base + "/" + kind, links[0])
                u = urlsplit(url)
                root = urlsplit(base)
                require(
                    len(links) == 1
                    and len(seen) < 4
                    and url not in seen
                    and (u.scheme, u.netloc) == ("https", root.netloc)
                    and u.path in (root.path + "/" + kind, root.path, root.path + "/")
                    and not u.fragment,
                    "Unsupported next page",
                )
                seen.add(url)
                bundle = http("GET", url, headers=h)
        for x in entries:
            require(check(x, patient) == kind and x.get("id"), "Unexpected resource")
            if not any(y["body"] == x for y in records):
                records.append(dict(id=uid(), kind=kind, source="remote", body=x))
    else:
        row = next((x for x in records if x["id"] == p["record"]), None)
        require(
            row
            and row["source"] == "local"
            and row["kind"] != "Patient"
            and not row.get("sent"),
            "Select an unsent non-demographic local record",
        )
        x = dict(row["body"])
        kind = check(x, patient)
        require(kind != "Consent", "Manage exchange authorization separately")
        x.pop("id", None)
        namespace = "urn:carebridge:record"
        x["identifier"] = x.get("identifier", []) + [
            dict(system=namespace, value=row["id"])
        ]
        h.update(
            {
                "If-None-Exist": urlencode({"identifier": namespace + "|" + row["id"]}),
                "Content-Type": "application/fhir+json",
            }
        )
        http("POST", base + "/" + kind, headers=h, json=x)
        row["sent"] = True


def composition(c, p, tenant):
    require(os.environ["OPENEHR_TENANT"] == tenant, "Configure the tenant EHR")
    eid = c["ehr"]
    require(
        str(uuid.UUID(eid)) == eid
        and re.fullmatch("[a-zA-Z0-9_.:-]{8,180}", p["composition"])
        and ".." not in p["composition"]
    )
    body = http(
        "GET",
        os.environ["OPENEHR_URL"].rstrip("/")
        + "/ehr/"
        + eid
        + "/composition/"
        + p["composition"],
        headers={
            "Authorization": "Bearer " + os.environ["OPENEHR_TOKEN"],
            "Accept": "application/json",
        },
    )
    require(
        body.get("_type") == "COMPOSITION"
        and body["uid"]["value"].split("::")[0] == p["composition"].split("::")[0],
        "Wrong composition",
    )
    if body not in c.setdefault("compositions", []):
        c["compositions"].append(body)


def verify(bill, processor, tenant):
    from decimal import Decimal

    require(os.environ["PAYMENT_TENANT"] == tenant, "Payment tenant mismatch")
    ref = "cb-" + bill["id"]
    if processor == "Paystack":
        result = http(
            "GET",
            "https://api.paystack.co/transaction/verify/" + ref,
            headers={"Authorization": "Bearer " + os.environ["PAYSTACK_KEY"]},
        )["data"]
        ok = (
            result["status"] == "success"
            and result["reference"] == ref
            and result["amount"] == bill["amount"]
        )
    else:
        result = http(
            "GET",
            "https://api.flutterwave.com/v3/transactions/verify_by_reference",
            params={"tx_ref": ref},
            headers={"Authorization": "Bearer " + os.environ["FLUTTERWAVE_KEY"]},
        )["data"]
        ok = (
            result["status"] == "successful"
            and result["tx_ref"] == ref
            and Decimal(str(result["amount"])) * 100 == bill["amount"]
        )
    require(ok and result["currency"] == "USD", "Unmatched payment")
    return processor + "-" + str(result["id"])
