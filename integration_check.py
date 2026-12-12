"""End-to-end stream check. Only run on a disposable loopback stack."""

import os, uuid, hashlib, json, time
from urllib.parse import urlsplit
from confluent_kafka import Consumer, TopicPartition
import redis

if (
    os.getenv("OIDC_ISSUER")
    or os.getenv("MODE", "demo") != "demo"
    or os.environ["KAFKA"] != "127.0.0.1:19092"
    or any(
        urlsplit(os.environ[k]).hostname != "127.0.0.1"
        for k in ("DATABASE_URL", "REDIS_URL")
    )
    or any(
        os.getenv(k)
        for k in (
            "OPENSEARCH",
            "FLUVIO",
            "TB_ADDRESSES",
            "OPS_WEBHOOK",
            "KAFKA_OPTIONS",
            "DAPR_PORT",
        )
    )
):
    raise RuntimeError("Use isolated synthetic stack")
import main, integrations as bridge

t = uuid.uuid4().hex
key = hashlib.sha256(t.encode()).hexdigest()
cache = redis.from_url(os.environ["REDIS_URL"])
topic = main.d.slug
events = []
for i in (1, 2):
    if i == 2:
        os.environ["DAPR_PORT"] = "13500"
    s, n = main.change(
        t,
        "fixture-actor",
        "new",
        dict(
            name="synthetic private " + str(i),
            sponsor="synthetic contact",
            city="Lagos",
            plan="Premium",
        ),
    )
    assert n == i
    events.append(s["history"][0]["id"])
    bridge.publish()
    latest = json.loads(cache.get(topic + ":latest:" + key))
    assert latest["rev"] == i and latest["id"] == events[-1]
    with main.db() as q:
        status = bridge.status(q, t)
        assert all(x["state"] == "sent" for x in status["delivery"]), status
    print(
        "Redis and",
        ("Kafka" if i == 1 else "Dapr to Kafka"),
        "acknowledged",
        flush=True,
    )
consumer = Consumer(
    {
        "bootstrap.servers": os.environ["KAFKA"],
        "group.id": "verify-" + t,
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest",
    }
)
try:
    parts = consumer.list_topics(topic, timeout=8).topics[topic].partitions
    consumer.assign([TopicPartition(topic, i, 0) for i in parts])
    until = time.monotonic() + 15
    seen = []
    while time.monotonic() < until and len(seen) < 2:
        msg = consumer.poll(0.5)
        if not msg or msg.error():
            continue
        x = json.loads(msg.value())
        if x.get("workspace") != key:
            continue
        assert set(x) == {"workspace", "rev", "action", "at", "id"}
        assert msg.key() == key.encode(), msg.key()
        seen.append(x["id"])
    assert seen == events, (seen, events)
    print("Both events consumed in order with the same partition key")
finally:
    consumer.close()

import tempfile
from lake.activity import snapshot

with tempfile.TemporaryDirectory() as tmp:
    for _ in range(2):
        assert snapshot(os.environ["DATABASE_URL"], t, tmp) == 2
    print("Daily Delta Lake and Parquet totals verified twice")
