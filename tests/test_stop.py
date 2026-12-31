import asyncio

from madplan.api import close_all


def test_a_connection_that_does_not_answer_does_not_keep_the_old_version_running():
    closed = []

    class Hangs:
        async def aclose(self):
            await asyncio.sleep(60)

    class Fails:
        async def aclose(self):
            raise RuntimeError("gone")

    class Works:
        async def aclose(self):
            closed.append(True)

    async def stop():
        clock = asyncio.get_running_loop().time
        started = clock()
        await close_all([Fails(), Works(), Hangs(), Hangs()], within=0.2)
        return clock() - started

    assert asyncio.run(stop()) < 2
    assert closed == [True]
