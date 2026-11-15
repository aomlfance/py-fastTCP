from typing import TypeAlias, Callable, Self, Any, Coroutine
from .socket_ import TakeHookSocket
from .utils import Async, Address, get_address
from ipaddress import ip_address, IPv6Address, IPv4Address
import asyncio

Producer = Callable[[], Coroutine]

class Conn[Add = Address]:
    sock_name: Add
    peer_name: Add

    def __init__(
            self,
            r: asyncio.StreamReader,
            w: asyncio.StreamWriter,
            home: ConnTable | None = None,
            timeout: int | float = float("inf"),
            buffer_size: int = 1024 * 1024
    ):
        self.socket = TakeHookSocket(r, w, timeout, buffer_size)
        self.sock_name, self.peer_name = get_address(self.socket.writer)

        self.hooks: list[Callable[[Self], Any]] = []
        self.socket.hooks.append(lambda _: self._call_conn_hooks())

        self.home = home
        self.hooks.append(lambda _: self._leave_home())

        self.reader_queue: asyncio.Queue[Producer] = asyncio.Queue()
        self.writer_queue: asyncio.Queue[Producer] = asyncio.Queue()

    async def _call_conn_hooks(self):
        error = None

        for h in self.hooks:
            try:
                await Async(h)(self)
            except BaseException as e:
                error = e

        if error is not None:
            raise error

    def _leave_home(self):
        if self.home is None:
            return

        try:
            self.home.table.remove(self)
        except KeyError:
            return

    async def aclose(self):
        await self.socket.aclose()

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