from typing import TypeAlias
from .socket_ import TakeHookSocket
from .context import ConnContext
from .tr import Transport
from .request import make_requests
from ipaddress import ip_address
import asyncio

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
        self.hooks = socket.hooks  # 保留引用

        # 对于UNIX DOMAIN目前不考虑
        sock_name: Address = socket.writer.get_extra_info("sockname")
        peer_name: Address = socket.writer.get_extra_info("peername")

        if not sock_name or not peer_name:
            raise ConnectionResetError("无法获得双方的地址,连接不可用.")

        self.long_ctx = ConnContext(
            sock_name=ip_address(sock_name[0]),
            peer_name=ip_address(peer_name[0])
        )

        self.hooks.append(lambda _: self._leave_home())

        self.home = home
        self.net_dp: asyncio.Queue[asyncio.Future[Res]] = asyncio.Queue()
        self.local_dp = asyncio.Queue()

        # 转交所有权
        self.transport = Transport(socket)

        self.write_queue = asyncio.Queue()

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