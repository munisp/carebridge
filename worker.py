import asyncio, os, datetime, sys
from temporalio import activity, workflow
from temporalio.client import Client
from temporalio.worker import Worker


@activity.defn
async def cycle() -> None:
    from main import sweep

    await asyncio.to_thread(sweep)
    if os.getenv("KAFKA"):
        from integrations import publish

        await asyncio.to_thread(publish)


@workflow.defn
class Operations:
    @workflow.run
    async def run(self) -> None:
        for _ in range(100):
            await workflow.execute_activity(
                cycle,
                start_to_close_timeout=datetime.timedelta(minutes=8),
                schedule_to_close_timeout=datetime.timedelta(minutes=20),
            )
            await workflow.sleep(300)
        workflow.continue_as_new()


async def run():
    from domain import slug

    client = await Client.connect(
        os.environ["TEMPORAL"],
        namespace=os.getenv("TEMPORAL_NAMESPACE", "default"),
        tls=os.getenv("TEMPORAL_TLS") == "1",
        api_key=os.getenv("TEMPORAL_API_KEY"),
    )
    if "serve" in sys.argv:
        from temporalio.exceptions import WorkflowAlreadyStartedError

        try:
            await client.start_workflow(
                Operations.run, id=slug + "-operations", task_queue=slug
            )
        except WorkflowAlreadyStartedError:
            pass
    if "start" in sys.argv:
        await client.start_workflow(
            Operations.run, id=slug + "-operations", task_queue=slug
        )
    else:
        await Worker(
            client, task_queue=slug, workflows=[Operations], activities=[cycle]
        ).run()


if __name__ == "__main__":
    asyncio.run(run())
