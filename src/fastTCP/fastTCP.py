import asyncio
from functools import wraps
from ipaddress import IPv4Address, IPv6Address
from typing import Literal, Any, Callable, Coroutine, TypeVar

from . import make_response
from .context import MsgContext, ConnContext
from .request import make_requests
from .bp import Blueprint
from .chain import go_through_chain, Ring, Level
from .frame.conn import Conn, Producer
from .frame.frame import BaseFrame
from .msg import ResponseMessage, RequestMessage
from warnings import warn

from .tr import Transport

_T = TypeVar("_T")

class Window:
    def __init__(self):
        self._dp: asyncio.Queue[Producer | None] = asyncio.Queue()
        self.closed: Literal[0, 1, 2] = 0
        self._sent_closing_signal = False
        self._task = asyncio.create_task(self._consume_loop())

    async def _consume_loop(self):
        cancelled = None

        while True:
            producer = await self._dp.get()

            if producer is None:
                self.closed = 2

                if cancelled: raise cancelled
                return

            core = producer()

            try:
                await core
            except asyncio.CancelledError as e:
                cancelled = e
            except BaseException as e:
                warn(f"{core!r} 引发了错误 {e!r}")
            else:
                continue

            self.send_close_signal()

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

    async def __call__(self, thing: Callable[..., Coroutine[Any, Any, _T]], *args, **kwargs) -> _T:
        if self.closed:
            raise IOError("window will or in closed.")

        fut = asyncio.get_running_loop().create_future()

        @wraps(thing)
        async def wrapper():
            try:
                fut.set_result(await thing(*args, **kwargs))
            except asyncio.CancelledError:
                raise
            except BaseException as e:
                fut.set_exception(e)

        self.push(wrapper)

        return await fut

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

        self._w_window = Window()
        self._r_window = Window()
        self._main_task = asyncio.create_task(self._main_loop())

        self.net_dq: asyncio.Queue[asyncio.Future] = asyncio.Queue()

    async def request(self, cmd: str, body: Any):
        fut = asyncio.get_running_loop().create_future()

        await self.net_dq.put(fut)
        await self._w_window(self.tr.send_req_msg, make_requests(cmd, body))

        return await fut

    async def _handle_req_msg(self, msg: RequestMessage):
        s_ctx = MsgContext(request=msg)

        handler = self.bp.query(msg.cmd)
        if handler is None:
            handler = lambda : 404

        await go_through_chain(
            (self.l_ctx, s_ctx),
            (Ring(Level.NoneResult, handler), )
        )

        res = make_response(s_ctx.result)

        self._w_window.push(lambda: self.tr.send_res_msg(res))

    async def _main_loop(self):
        while True:
            try:
                msg = await self._r_window(self.tr.receive)
            except IOError, ConnectionResetError:
                await self.conn.aclose()
                return

            if isinstance(msg, ResponseMessage):
                if self.net_dq.empty():
                    continue

                self.net_dq.get_nowait().set_result(msg)
                continue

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