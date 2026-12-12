"""Optional outbound services for a private development network."""

import os, json, hashlib, urllib.request, uuid
from domain import slug


def payment_intent(ref, source, destination, minor):
    if type(minor) != int or minor <= 0 or not ref:
        raise ValueError("Invalid payment")
    return dict(
        homeTransactionId=ref,
        **{"from": source},
        to=destination,
        amountType="SEND",
        currency="USD",
        amount=f"{minor//100}.{minor%100:02}",
        transactionType="TRANSFER",
    )


def preview_sdk(intent):
    # Restricted to the developer's local Mojaloop simulator.
    req = urllib.request.Request(
        "http://127.0.0.1:4001/transfers",
        json.dumps(intent).encode(),
        {"Content-Type": "application/json", "Accept": "application/json"},
    )
    return json.load(urllib.request.urlopen(req, timeout=10))


def mirror_test_entry(ref, debit, credit, minor):
    import tigerbeetle as tb

    if debit == credit or minor <= 0:
        raise ValueError("Invalid journal")
    client = tb.ClientSync(cluster_id=0, replica_addresses="127.0.0.1:3000")
    tid = uuid.uuid5(uuid.NAMESPACE_URL, slug + "/" + ref).int
    result = client.create_transfers(
        [
            tb.Transfer(
                id=tid,
                debit_account_id=debit,
                credit_account_id=credit,
                amount=minor,
                ledger=1,
                code=1,
            )
        ]
    )[0]
    if result.status not in (
        tb.CreateTransferStatus.CREATED,
        tb.CreateTransferStatus.EXISTS,
    ):
        raise ValueError(str(result.status))
    return tid


def publish():
    from main import db
    from confluent_kafka import Producer

    producer = Producer(
        {
            "bootstrap.servers": os.environ["KAFKA"],
            "enable.idempotence": True,
            **json.loads(os.getenv("KAFKA_OPTIONS", "{}")),
        }
    )
    with db() as q:
        events = q(
            "SELECT id,tenant,body FROM events WHERE sent=0 ORDER BY tenant,rev LIMIT 100"
        ).fetchall()
    for eid, tenant, raw in events:
        event = json.loads(raw)
        data = {k: event[k] for k in ["id", "action", "at", "rev"]}
        key = hashlib.sha256(tenant.encode()).hexdigest()
        data["workspace"] = key
        blob = json.dumps(data).encode()
        if os.getenv("DAPR_PORT"):
            url = (
                "http://127.0.0.1:"
                + os.environ["DAPR_PORT"]
                + "/v1.0/publish/bus/"
                + slug
                + "?metadata.rawPayload=true"
            )
            with urllib.request.urlopen(
                urllib.request.Request(url, blob, {"Content-Type": "application/json"}),
                timeout=5,
            ) as resp:
                if resp.status != 204:
                    raise RuntimeError("Dapr rejected")
        else:
            errors = []
            producer.produce(
                slug, key=key, value=blob, on_delivery=lambda e, m: errors.append(e)
            )
            if producer.flush(10) or errors != [None]:
                raise RuntimeError("Kafka delivery failed")
        if os.getenv("OPENSEARCH"):
            req = urllib.request.Request(
                os.environ["OPENSEARCH"] + "/" + slug + "/_doc/" + eid,
                blob,
                {
                    "Content-Type": "application/json",
                    **(
                        {"Authorization": os.environ["SEARCH_AUTH"]}
                        if os.getenv("SEARCH_AUTH")
                        else {}
                    ),
                },
                method="PUT",
            )
            urllib.request.urlopen(req, timeout=5).close()
        if os.getenv("REDIS_URL"):
            import redis

            redis.from_url(os.environ["REDIS_URL"]).setex(
                slug + ":latest:" + key, 3600, blob
            )
        if os.getenv("FLUVIO"):
            import subprocess

            subprocess.run(
                ["fluvio", "produce", slug], input=blob + b"\n", check=True, timeout=10
            )
        with db() as q:
            q("UPDATE events SET sent=1 WHERE id=?", (eid,))


if __name__ == "__main__":
    publish()
