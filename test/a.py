from typing import Annotated

from fastTCP.unification_socket import FastTCP
from fastTCP.context import ConnContext, MsgContext
from asyncio import run

from fastTCP.injection import Depend

app = FastTCP()

async def print_ctx(lc: ConnContext, sc: MsgContext):
    print(lc, sc)

@app.route("global")
async def hello(socket: Annotated[str, Depend(print_ctx)], lc: ConnContext):
    lc["1"] = "dwjdoojo"
    return "ok"

run(app.serve_forever("127.0.0.1", 8080))