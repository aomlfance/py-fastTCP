from typing import TypeAlias, Callable, Self, Any
from .socket_ import TakeHookSocket
from .utils import Async
from ipaddress import ip_address
import asyncio

Host: TypeAlias = str
Address: TypeAlias = tuple[Host, ...]

class Conn:
    def __init__(
            self,
            r: asyncio.StreamReader,
            w: asyncio.StreamWriter,
            home: ConnTable | None = None,
            timeout: int | float = float("inf"),
            buffer_size: int = 1024 * 1024
    ):
        self.socket = TakeHookSocket(r, w, timeout, buffer_size)
        self.hooks: list[Callable[[Self], Any]] = []
        self.socket.hooks.append(lambda _: self._call_conn_hooks())

        # 对于UNIX DOMAIN目前不考虑
        sock_name: Address | None = self.socket.writer.get_extra_info("sockname")
        peer_name: Address | None = self.socket.writer.get_extra_info("peername")
        if not sock_name or not peer_name:
            raise ConnectionResetError("无法获得双方的地址,连接不可用.")
        self.sock_name = ip_address(sock_name[0])
        self.peer_name = ip_address(peer_name[0])

        self.home = home
        self.hooks.append(lambda _: self._leave_home())

        self.net_dp = asyncio.Queue()
        self.local_dp = asyncio.Queue()
        self.write_queue = asyncio.Queue()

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