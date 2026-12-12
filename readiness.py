"""Read-only launch report. Runtime checks and organizational evidence are separate."""

import json, os, datetime as dt, sys
from pathlib import Path
from preflight import inspect
from billing import PLANS

AREAS = (
    "gateway_and_identity",
    "screening_and_provider_contracts",
    "clinical_signoff",
    "emergency_and_offline_drill",
    "privacy_and_security",
    "funds_and_reconciliation",
    "devices_and_mobile",
    "ehr_acceptance",
    "backup_restore_and_failover",
    "capacity_and_monitoring",
)


def report(env, evidence, runtime):
    blockers = inspect(env, PLANS)
    if env.get("MODE") != "deployed":
        blockers.append("Deployment mode not set")
    for key in (
        "AUTOMATION_TENANT",
        "PARTNER_URL",
        "FHIR_URL",
        "DEVICE_GATEWAYS",
        "REVIEWED_RULES",
        "ICE_SERVERS",
    ):
        if env.get(key, "").strip() in ("", "{}", "[]"):
            blockers.append(key + " not configured")
    if env.get("FAMILY_ALERTS") != "live":
        blockers.append("Family delivery is simulated")
    if env.get("FHIR_TENANT") != env.get("AUTOMATION_TENANT"):
        blockers.append("FHIR and partner tenant mismatch")
    if env.get("SCHEDULER") != "temporal" or env.get("TEMPORAL_TLS") != "1":
        blockers.append("Temporal with TLS not selected")
    if not runtime:
        blockers.append("No runtime observation")
    else:
        enabled = set(runtime["enabled"])
        for k in ("tigerbeetle", "redis"):
            if k not in enabled:
                blockers.append(k + " not enabled")
        if not enabled.intersection({"kafka", "dapr"}):
            blockers.append("No streaming destination")
        blockers.extend(runtime["warnings"])
        for k in enabled:
            if not any(
                x["destination"] == k and x["state"] == "sent"
                for x in runtime["delivery"]
            ):
                blockers.append(k + " has no confirmed delivery")
    if env.get("BILLING_MODE") != "live":
        blockers.append("Subscriptions in test mode")
    # A hard software constraint. Never infer payout readiness from subscription settings.
    blockers.append(
        "Caregiver checkout and transfer worker accepts Stripe test keys only"
    )
    missing = []
    for area in AREAS:
        item = evidence.get(area, {})
        try:
            ok = (
                all(
                    isinstance(item[k], str) and item[k].strip()
                    for k in ("owner", "reference", "valid_until")
                )
                and dt.date.fromisoformat(item["valid_until"])
                >= dt.datetime.now(dt.timezone.utc).date()
            )
        except (TypeError, KeyError, ValueError):
            ok = False
        if not ok:
            missing.append(area)
    return dict(
        decision="NO-GO" if blockers or missing else "REVIEW",
        technical_blockers=blockers,
        evidence_missing_or_expired=missing,
    )


def read_runtime():
    import psycopg, integrations

    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as c:
        c.read_only = True
        return integrations.status(
            lambda sql, params=(): c.execute(sql.replace("?", "%s"), params),
            os.environ["AUTOMATION_TENANT"],
        )


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--runtime", action="store_true")
    p.add_argument("--evidence", default="deploy/evidence.example.json")
    args = p.parse_args()
    data = json.loads(Path(args.evidence).read_text())
    runtime = None
    if args.runtime:
        try:
            runtime = read_runtime()
        except Exception:
            print("Runtime observation unavailable", file=sys.stderr)
    result = report(os.environ, data, runtime)
    print(json.dumps(result, indent=2))
    sys.exit(2 if result["decision"] == "NO-GO" else 0)
