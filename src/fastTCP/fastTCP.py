import asyncio
from ipaddress import IPv4Address, IPv6Address
from typing import Literal
from .context import MsgContext, ConnContext
from .route import Blueprint
from .frame.conn import Conn, Producer
from .frame.frame import BaseFrame
from .msg import ResponseMessage
from warnings import warn
from .tr import Transport

class Session:
    def __init__(self, conn: Conn[IPv4Address | IPv6Address]):
        self.conn = conn
        self.tr = Transport(self.conn.socket)
        self.long_ctx = ConnContext(
            peer_name= self.conn.peer_name,
            sock_name= self.conn.sock_name
        )
        self.net_dq: asyncio.Queue[asyncio.Future[ResponseMessage]] = asyncio.Queue()

class Window:
    def __init__(self):
        self._dp: asyncio.Queue[Producer | None] = asyncio.Queue()
        self.closed: Literal[0, 1, 2] = 0
        self._sent_closing_signal = False
        self._task = asyncio.create_task(self._consume_loop())

    async def _consume_loop(self):
        while (producer := await self._dp.get()) is not None:
            core = producer()

            try:
                await core
            except BaseException as e:
                warn(f"{core!r} 引发了错误 {e!r}")
                self.send_close_signal()

        self.closed = 2

    def push(self, event: Producer):
        if self.closed:
            raise IOError("window will or in closed.")
        else:
            self._dp.put_nowait(event)

    def send_close_signal(self):
        if self._sent_closing_signal:
            return

        self._dp.put_nowait(None)
        self._sent_closing_signal = True
        self.closed = 1

class FastTCP(BaseFrame):
    def __init__(self):
        super().__init__()
        self.bp = Blueprint()

    def route(self, *args, **kwargs):
        return self.bp.route(*args, **kwargs)

    async def handler(self, conn: Conn[IPv6Address | IPv4Address]):
        write_window = Window()
        conn.hooks.append(lambda _: write_window.send_close_signal())

        session = Session(conn)

        while True:
            try:
                msg = await session.tr.receive()
            except ConnectionResetError:
                break

            if isinstance(msg, ResponseMessage):
                if session.net_dq.empty():
                    return

                session.net_dq.get_nowait().set_result(msg)
                return

            short_ctx = MsgContext(request=msg)

            chain = self.bp.get_chain(msg.cmd)

            res = await chain(session.long_ctx, short_ctx)

            write_window.push(lambda : session.tr.send_res_msg(res))