from typing import Annotated

from fastTCP.unification_socket import FastTCP
from fastTCP.context import Context
from asyncio import run

from fastTCP.injection import Depend

app = FastTCP()

async def print_ctx(ctx: Context):
    print(ctx.short)

@app.route("global")
async def hello(socket: Annotated[str, Depend(print_ctx)]):
    return "ok"

run(app.serve_forever("127.0.0.1", 8080))