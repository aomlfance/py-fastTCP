from logging import basicConfig
from fastTCP import FastTCP
from asyncio import run

basicConfig(level=0)

app = FastTCP()

async def main():
    session = await app.connect('127.0.0.1', 8080)

    print(await session.request("global", "DD"))
    await session.request("global", "dwd")

run(main())
