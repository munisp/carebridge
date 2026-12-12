"""Synthetic receipts only. This module is excluded from deployment images."""

import datetime as dt
import family


def process(oid, t, m, k, p, prior):
    result = dict(reference="SIM-" + oid)
    if k == "screen":
        result.update(
            checks=dict(identity=True, license=True, criminal=True, references=True),
            expires=str(family.today() + dt.timedelta(days=90)),
        )
    elif k == "sync":
        result.update(
            records=[
                dict(
                    id=oid,
                    kind="Observation",
                    source="remote",
                    body=dict(
                        resourceType="Observation",
                        id=oid,
                        subject={"reference": "Patient/" + p["patient"]},
                        status="final",
                        code={"text": "Simulation only"},
                    ),
                )
            ]
        )
    elif k == "publish":
        result.update(reference=p["row"]["id"])
    return result
