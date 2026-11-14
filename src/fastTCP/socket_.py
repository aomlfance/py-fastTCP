import asyncio
import struct
from .utils import Async
from .request_dq import RequestDequeManager
from typing import Any, Protocol, Callable, Self
from .exceptions import ExitSignal
import io
from .msg import RequestMessage, ResponseMessage, _UnificationMessage
from .request import make_requests

class Socket(Protocol):
    """实际向外开放的类"""
    # 实际接收由路由处理
    address: tuple

    async def request(self, cmd: str , body: Any) -> ResponseMessage: ...

class BaseSocket:
    def __init__(
            self,
            reader: asyncio.StreamReader,
            writer: asyncio.StreamWriter,
            timeout: int | float = float('inf'),
            buffer_size: int = 1024 * 64
    ):
        self.reader = reader
        self.writer = writer

        self.timeout = timeout
        self.buffer_size = buffer_size

    async def read(self, size: int, timeout: int | float | None = None):
        if timeout is None:
            timeout = self.timeout

        try:
            chunk = await asyncio.wait_for(
                self.reader.read(size),
                timeout
            )
        except asyncio.TimeoutError:
            raise ExitSignal("超时")

        if not chunk:
            raise ExitSignal("连接结束")
        else:
            return chunk

    async def readexactly(self, size: int, timeout: int | float | None = None, buffer_size: int | None = None):
        if buffer_size is None:
            buffer_size = self.buffer_size

        surplus_size = size
        bytes_io = io.BytesIO()

        while surplus_size > 0:
            chunk = await self.read(
                surplus_size if surplus_size < buffer_size else buffer_size,
                timeout
            )
            surplus_size -= len(chunk)
            bytes_io.write(chunk)

        return bytes_io.getvalue()

    def write(self, bytes_: bytes):
        self.writer.write(bytes_)

    async def drain(self):
        await self.writer.drain()

    async def aclose(self):
        self.writer.close()

        await self.writer.wait_closed()

class TakeHookSocket(BaseSocket):
    def __init__(
            self,
            reader: asyncio.StreamReader,
            writer: asyncio.StreamWriter,
            timeout: int | float = float('inf'),
            buffer_size: int = 1024 * 64
    ):
        super().__init__(reader, writer, timeout, buffer_size)

        self.hooks: list[
            Callable[[Self], Any]
        ] = []

    async def aclose(self):
        await super().aclose()

        error = None

        for h in self.hooks:
            try:
                await Async(h)(self)
            except BaseException as e:
                error = e

        if error is not None:
            raise error