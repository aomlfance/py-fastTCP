from typing import Callable, Any, TypeAlias, Coroutine
from ipaddress import ip_address
from .context import ConnContext
from .socket_ import TakeHookSocket
from .tr import Transport
from .exceptions import ExitSignal
from .handler import process_msg
from .route import Blueprint
from .utils import Async
import asyncio
import logging
from .request import make_requests

from types import TracebackType

logger = logging.getLogger(__name__)

NORMAL_EXIT_ACTION = ExitSignal, ConnectionAbortedError, ConnectionResetError, BrokenPipeError

Host: TypeAlias = str
Address: TypeAlias = tuple[Host, ...] | None

class Conn[Res]:
    def __init__(
            self,
            r: asyncio.StreamReader,
            w: asyncio.StreamWriter,
            home: ConnTable | None = None,
            timeout: int | float = float("inf"),
            buffer_size: int = 1024 * 1024
    ):
        socket = TakeHookSocket(r, w, timeout, buffer_size)
        self.hooks = socket.hooks # 保留引用

        # 对于UNIX DOMAIN目前不考虑
        sock_name: Address = socket.writer.get_extra_info("sockname")
        peer_name: Address = socket.writer.get_extra_info("peername")

        if not sock_name or not peer_name:
            raise ConnectionResetError("无法获得双方的地址,连接不可用.")

        self.long_ctx = ConnContext(
            sock_name = ip_address(sock_name[0]),
            peer_name = ip_address(peer_name[0])
        )

        self.hooks.append(lambda _: self._leave_home())

        self.home = home
        self.net_dp: asyncio.Queue[asyncio.Future[Res]] = asyncio.Queue()
        self.local_dp = asyncio.Queue()

        # 转交所有权
        self.transport = Transport(socket)

    async def request(self, cmd: str, data) -> Res:
        fut = asyncio.Future()
        await self.net_dp.put(fut)

        await self.transport.send_req_msg(make_requests(cmd, data))

        return await fut

    def _leave_home(self):
        if self.home is None:
            return

        try:
            self.home.table.remove(self)
        except KeyError:
            return

    async def aclose(self):
        await self.transport.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        await self.aclose()

class ConnTable:
    def __init__(self):
        self.table: set[Conn] = set()

    def add_conn(self, r: asyncio.StreamReader, w: asyncio.StreamWriter):
        conn = Conn(r, w, self)
        self.table.add(conn)
        return conn

    def __iter__(self):
        return iter(self.table)

    def __len__(self):
        return len(self.table)

    def __repr__(self) -> str:
        return repr(self.table)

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
        try:
            async with conn:
                while True:
                    await process_msg(self, conn.long_ctx, conn.transport, logger)
        except NORMAL_EXIT_ACTION as e:
            logger.debug("conn 常退出", e)
        except Exception as e:
            logger.error("conn 错误", e)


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
