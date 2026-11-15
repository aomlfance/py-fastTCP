from functools import wraps
from typing import Callable, Any, Coroutine, TypeVar
from .socket_ import TakeHookSocket
from .utils import Async, Address, get_address
import asyncio

from types import TracebackType

Producer = Callable[[], Coroutine]
Pipe = asyncio.Queue[Producer]

_T = TypeVar("_T")

class Conn[Add = Address]:
    sock_name: Add
    peer_name: Add

    def __init__(
            self,
            socket: TakeHookSocket,
            home: ConnTable | None = None
    ):
        self.socket = socket
        self.sock_name, self.peer_name = get_address(self.socket.writer)

        self.hooks: list[Callable[[Conn], Any]] = []
        self.socket.hooks.append(lambda _: self._call_conn_hooks())

        self.home = home
        self.hooks.append(type(self)._leave_home)

        self.reader_queue: asyncio.Queue[Producer] = asyncio.Queue() # 先保持对称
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

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc_val: BaseException | None, exc_tb: TracebackType | None):
        await self.aclose()

        if exc_type is None:
            return None

        if issubclass(exc_type, ConnectionError):
            return True
        else:
            return False

    async def aclose(self):
        await self.socket.aclose()

class ConnTable:
    def __init__(self):
        self.table: set[Conn] = set()

    def add_conn(self, r: asyncio.StreamReader, w: asyncio.StreamWriter):
        conn = Conn(TakeHookSocket(r, w), self)
        self.table.add(conn)
        return conn

    def __iter__(self):
        return iter(self.table)

    def __len__(self):
        return len(self.table)

    def __repr__(self) -> str:
        return repr(self.table)