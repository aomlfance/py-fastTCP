from typing import Annotated

from fastTCP.unification_socket import FastTCP
from fastTCP.injection import LongContext, ShortContext
from asyncio import run

from fastTCP.injection import Depend

app = FastTCP()

async def print_ctx(lc: LongContext, sc: ShortContext):
    print(lc, sc)

@app.route("global")
async def hello(socket: Annotated[str, Depend(print_ctx)], lc: LongContext):
    lc["1"] = "dwjdoojo"
    return "ok"

run(app.serve_forever("127.0.0.1", 8080))