"""Offline configuration checks. Values are never printed."""

import os


def inspect(env, plans):
    errors = []
    for k in [
        "DATABASE_URL",
        "PUBLIC_URL",
        "OIDC_ISSUER",
        "OIDC_SECRET",
        "COOKIE_KEY",
        "STRIPE_KEY",
        "STRIPE_WEBHOOK",
    ] + ["PRICE_" + x.upper() for x in plans]:
        if not env.get(k):
            errors.append(k + " missing")
    for k in ("PUBLIC_URL", "OIDC_ISSUER"):
        if not env.get(k, "").startswith("https://"):
            errors.append(k + " needs HTTPS")
    if len(env.get("COOKIE_KEY", "")) < 32:
        errors.append("COOKIE_KEY too short")
    if not env.get("DATABASE_URL", "").startswith(("postgresql://", "postgres://")):
        errors.append("Postgres URL required")
    if env.get("BILLING_MODE", "test") not in ("live", "test"):
        errors.append("Invalid billing mode")
    if env.get("BILLING_MODE") == "live" and env.get("ENABLE_LIVE_BILLING") != "yes":
        errors.append("Live billing is locked")
    if env.get("OPS_WEBHOOK") and not env.get("OPS_SIGNING_KEY"):
        errors.append("Notification signing key missing")
    if env.get("MODEL_URL") and not env.get("MODEL_NAME"):
        errors.append("MODEL_NAME missing")
    if env.get("SMART_CLIENT_ID"):
        for key in (
            "FHIR_URL",
            "SMART_KEY_FILE",
            "SMART_KEY_ID",
            "SMART_TOKEN_URL",
            "SMART_SCOPES",
        ):
            if not env.get(key):
                errors.append(key + " missing")
        if not env.get("SMART_TOKEN_URL", "").startswith("https://"):
            errors.append("SMART needs HTTPS")
    if env.get("FHIR_URL") and (
        (not env.get("FHIR_TOKEN") and not env.get("SMART_CLIENT_ID"))
        or not env.get("FHIR_TENANT")
        or not env["FHIR_URL"].startswith("https://")
    ):
        errors.append("FHIR tenant, credential and HTTPS required")
    if len(set(env.get("PRICE_" + x.upper()) for x in plans)) != len(plans):
        errors.append("Each tier needs a distinct price")
    return errors


if __name__ == "__main__":
    from billing import PLANS

    errors = inspect(os.environ, PLANS)
    if errors:
        raise SystemExit("\n".join(errors))
    print("Basic configuration present. External acceptance testing still required.")
