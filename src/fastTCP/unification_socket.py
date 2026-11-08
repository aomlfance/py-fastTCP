from typing import Callable, Any, TypeAlias
from ipaddress import ip_address
from .context import ConnContext
from .socket_ import _Socket
from .exceptions import ExitSignal
from .handler import process_msg
from .route import Blueprint
import asyncio
import logging

from types import TracebackType

logger = logging.getLogger(__name__)

NORMAL_EXIT_ACTION = ExitSignal, ConnectionAbortedError, ConnectionResetError, BrokenPipeError

def _log_exit_log(conn: "Conn", exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None):
    if not(exc_type and exc_val and exc_tb):
        return

    if exc_type in NORMAL_EXIT_ACTION:
        logger.info(f"连接常退出: " + exc_type.__name__)

Host: TypeAlias = str
Address: TypeAlias = tuple[Host, ...] | None

class Conn:
    def __init__(self, r: asyncio.StreamReader, w: asyncio.StreamWriter, home: ConnTable | None = None):
        self.reader = r
        self.writer = w

        self.socket = _Socket(r, w)

        # 对于UNIX DOMAIN目前不考虑
        sock_name: Address = self.writer.get_extra_info("sockname")
        peer_name: Address = self.writer.get_extra_info("peername")

        if not sock_name or not peer_name:
            raise ConnectionResetError("无法获得双方的地址,连接不可用.")

        self.long_ctx = ConnContext(
            sock_name = ip_address(sock_name[0]),
            peer_name = ip_address(peer_name[0])
        )

        self.home = home
        self.exit_hooks: list[Callable[[Conn, type[BaseException] | None, BaseException | None, TracebackType | None], Any]] = []

    async def aclose(self):
        self.writer.close()
        await self.writer.wait_closed()

        if self.home is None:
            return

        try:
            self.home.table.remove(self)
        except KeyError:
            pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None):
        await self.aclose()

        for c in self.exit_hooks:
            c(self, exc_type, exc_val, exc_tb)

        if exc_type in NORMAL_EXIT_ACTION:
            return True # 静默

        return None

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

def _take_exit_log_hook(conn: Conn) -> Conn:
    conn.exit_hooks.append(_log_exit_log)
    return conn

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
        async with conn:
            while not conn.socket.writer.is_closing():
                await process_msg(self, conn.long_ctx, conn.socket, logger)

    async def serve_forever(self, *args, **kwargs):
        async with await asyncio.start_server(
                (
                        lambda r, w:
                        self._main_handler(
                            _take_exit_log_hook(self.conn_table.add_conn(r, w))
                        )
                ),  # -> Core
                *args, **kwargs
        ) as server:
            await server.serve_forever()

    async def connect(self, *args, **kwargs):
        r, w = await asyncio.open_connection(*args, **kwargs)

        conn = _take_exit_log_hook(self.conn_table.add_conn(r, w))

        asyncio.create_task(self._main_handler(conn))

        return conn
