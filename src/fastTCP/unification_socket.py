from .tr import Transport
from .conn import Conn, ConnTable, Pipe
from .exceptions import ExitSignal
from .context import MsgContext
from .route import Blueprint
from .msg import ResponseMessage
import asyncio
import logging

logger = logging.getLogger(__name__)

NORMAL_EXIT_ACTION = ExitSignal, ConnectionAbortedError, ConnectionResetError, BrokenPipeError

async def _one_thing(bp: Blueprint, conn: Conn):
    msg = await conn.transport.receive()

    if isinstance(msg, ResponseMessage):
        if conn.net_dp.empty():
            return

        conn.net_dp.get_nowait().set_result(msg)
        return

    short_ctx = MsgContext(request= msg)

    res = await bp.get_chain(msg.cmd)(conn.long_ctx, short_ctx)

    await conn.transport.send_res_msg(res)

    logger.info(f"{msg.cmd} - {msg.body}")

async def serialize(conn: Conn, pipe: Pipe):
    async with conn:
        while True:
            await (await pipe.get())()

async def receive(conn: Conn):
    await Transport(conn.socket).receive()

async def create_receive_loop(conn: Conn):
    ...

class FastTCP(Blueprint):
    # 在这里需要理解socket的本质
    # 这里论述一下, 因为以下要统一, 并且server client也是有一个共同的基
    # server占一个socket用来接受连接, 再把该连接剥离为一个socket即(>2). 不过内核中我们维护connection(管道的语义)
    # client是直接占一个fd来连接, 不用剥离(也可以说已经剥离了)
    # server与client都只是基于socket再吧了吧里的
    def __init__(self):
        super().__init__()

        self.conn_table = ConnTable()

    async def _main_handler(self, conn: Conn):
        ...

    async def _handler(self, conn: Conn):
        asyncio.create_task(serialize(conn, conn.reader_queue))
        asyncio.create_task(serialize(conn, conn.writer_queue))
        await self._main_handler(conn)

    async def serve_forever(self, *args, **kwargs):
        async with await asyncio.start_server(
                (
                        lambda r, w:
                        self._main_handler(
                            self.conn_table.add_conn(r, w)
                        )
                ),  # -> Core
                *args, **kwargs
        ) as server:
            await server.serve_forever()

    async def connect(self, *args, **kwargs):
        r, w = await asyncio.open_connection(*args, **kwargs)

        conn = self.conn_table.add_conn(r, w)

        asyncio.create_task(self._main_handler(conn))

        return conn
