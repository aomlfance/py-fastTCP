import asyncio
from functools import wraps
from ipaddress import IPv4Address, IPv6Address
from typing import Literal, Any, Callable, Coroutine, TypeVar, Protocol, Awaitable
from . import make_response
from .context import MsgContext, ConnContext
from .request import make_requests
from .bp import Blueprint
from .chain import go_through_chain
from .frame.conn import Conn, Producer
from .frame.frame import BaseFrame
from .msg import ResponseMessage, RequestMessage
from warnings import warn
import contextvars

from .tr import Transport

context_var = contextvars.ContextVar("connection context")

class Session:
    def __init__(
            self,
            bp: Blueprint,
            conn: Conn[IPv4Address | IPv6Address]
    ):
        self.bp =  bp

        self.conn = conn
        self.l_ctx = ConnContext(
            peer_name= self.conn.peer_name,
            sock_name= self.conn.sock_name
        )

        self.tr = Transport(self.conn.socket)

        self._w_lock = asyncio.Lock()
        self._r_lock = asyncio.Lock()

        context_var.set({})

        self._main_task = asyncio.create_task(self._main_loop())

        self.net_dq: asyncio.Queue[asyncio.Future] = asyncio.Queue()

    async def request(self, cmd: str, body: Any):
        fut = asyncio.get_running_loop().create_future()

        await self.net_dq.put(fut)

        async with self._w_lock:
            await self.tr.send_req_msg(make_requests(cmd, body))

        return await fut

    async def _handle_req_msg(self, msg: RequestMessage):
        print(context_var.get())
        s_ctx = MsgContext(request=msg)

        handler = self.bp.query(msg.cmd)
        if handler is None:
            handler = lambda : 404

        await go_through_chain(
            (self.l_ctx, s_ctx),
            (handler, )
        )

        res = make_response(s_ctx.result)

        async with self._w_lock:
            await self.tr.send_res_msg(res)

    async def _main_loop(self):
        async with self.conn:
            while True:
                async with self._r_lock:
                    msg = await self.tr.receive()

                if isinstance(msg, ResponseMessage):
                    if self.net_dq.empty():
                        continue

                    self.net_dq.get_nowait().set_result(msg)
                    continue

                if context_var not in asyncio.current_task().get_context():
                    context_var.set({})
                else:
                    print("dw")

                asyncio.create_task(self._handle_req_msg(msg))

class _FFrame(BaseFrame):
    def __init__(self, bp: Blueprint):
        super().__init__()
        self.bp = bp

    async def handler(self, conn: Conn):
        Session(self.bp, conn)

class FastTCP:
    def __init__(self):
        self.bp = Blueprint()
        self.frame = _FFrame(self.bp)

    def route(self, *args, **kwargs):
        return self.bp.route(*args, **kwargs)

    def serve_forever(self, *args, **kwargs):
        return self.frame.serve_forever(*args, **kwargs)

    async def connect(self, *args, **kwargs):
        return Session(self.bp, await self.frame.connect(*args, **kwargs))