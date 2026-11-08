from fastTCP.unification_socket import FastTCP
from asyncio import run

app = FastTCP()
app2 = FastTCP()

async def main():
    await app.connect('127.0.0.1', 8080)

    await next(iter(app.conn_table.table)).socket.request("global", "FastTCP")
    await next(iter(app.conn_table.table)).socket.request("global", "FastTCP")

run(main())
