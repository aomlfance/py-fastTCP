import asyncio
from .frame.conn import Conn, Pipe, Producer
from .frame.frame import BaseFrame
from .msg import RequestMessage, ResponseMessage
from .tr import Transport

class Session:
    def __init__(self, conn: Conn):
        self.conn = conn

        self.tr = Transport(conn.socket)

        self.net_dq: asyncio.Queue[asyncio.Future[ResponseMessage]] = asyncio.Queue()

async def shunt(tr: Transport):
    await tr.receive()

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
        w_pipe = asyncio.Queue()

        await with_serial_task(conn.hooks, w_pipe)

        session = Session(conn)

        while True:
            msg = await session.tr.receive()

            if isinstance(msg, ResponseMessage):
                if session.net_dq.empty():
                    return

                session.net_dq.get_nowait().set_result(msg)

