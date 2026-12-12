"""Non-urgent integrations run separately from responder and Temporal workers."""

from main import db, dsn, change
import logging, time, logistics


def run():
    logistics.work(db, dsn)
    with db() as q:
        tenants = q(
            "SELECT DISTINCT tenant FROM operations WHERE state='received'"
        ).fetchall()
    for (tenant,) in tenants:
        try:
            change(tenant, "partner-worker", "tick", {})
        except Exception:
            logging.exception("Partner reconciliation pending")


if __name__ == "__main__":
    from integrations import beat

    while True:
        try:
            run()
            beat(db, "partners")
        except Exception:
            logging.exception("Partner queue unavailable")
        time.sleep(3)
