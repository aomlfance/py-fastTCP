import asyncio
from .frame.conn import Conn, Pipe
from .frame.frame import BaseFrame
from .msg import RequestMessage
from .tr import Transport

async def serial(pipe: Pipe):
    while True:
        x = await pipe.get()

        if x is None:
            return

        try:
            await x()
        except (ConnectionResetError, BrokenPipeError):
            continue

async def with_serial_task(hooks: list, pipe: Pipe):
    asyncio.create_task(serial(pipe))

    async def send_exit(_):
        await pipe.put(None)

    hooks.append(send_exit)

async def ont_thing(tr: Transport):
    msg = await tr.receive()

    if not isinstance(msg, RequestMessage):
        return



class FastTCP(BaseFrame):
    async def handler(self, conn: Conn):
        r_pipe = asyncio.Queue()
        w_pipe = asyncio.Queue()

        await with_serial_task(conn.hooks, r_pipe)
        await with_serial_task(conn.hooks, w_pipe)

        tran_sport = Transport(conn.socket)

        while True:
            await r_pipe.put(tran_sport.receive())