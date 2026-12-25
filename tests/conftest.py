import aiohttp
import pytest

from gpulab.machines import Machine
from gpulab.sim import Sim, serve

QWEN = "Qwen4-35B-A3B-STQ-"
FILES = {"small": QWEN + "2.000bpw-6GB-8GB.basalt", "big": QWEN + "4.000bpw-24GB.basalt"}


@pytest.fixture
async def session():
    async with aiohttp.ClientSession() as s:
        yield s


@pytest.fixture
async def sim():
    made = Sim([("Pretend card", 15.9)], FILES, "big")
    runner, made.url = await serve(made)
    yield made
    await runner.cleanup()


def config(url: str, **more) -> dict:
    return {"id": "m1", "name": "Bench box", "url": url, "key": "", "ssh": "", "key_path": "", "config_path": "",
            "models_path": "", "may_load": True, "simulated": True, "packs": FILES, "cards": [], **more}


@pytest.fixture
async def machine(sim, session):
    made = Machine(config(sim.url), session)
    await made.look()
    yield made
    await made.close()


@pytest.fixture
async def aiohttp_server_factory():
    """A chat server that answers as a function says: (status, error) or (200, the chunks to stream)."""
    import asyncio
    import json

    from aiohttp import web
    runners = []

    async def make(handler, pause: float = 0.0) -> str:
        async def chat(request):
            status, out = await handler(await request.json())
            if status != 200:
                return web.json_response(out, status=status)
            response = web.StreamResponse()
            await response.prepare(request)
            for chunk in out:
                await response.write(f"data: {json.dumps(chunk)}\n\n".encode())
                await asyncio.sleep(pause)
            await response.write(b"data: [DONE]\n\n")
            return response

        app = web.Application()
        app.router.add_post("/v1/chat/completions", chat)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        runners.append(runner)
        return f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"

    yield make
    for runner in runners:
        await runner.cleanup()
