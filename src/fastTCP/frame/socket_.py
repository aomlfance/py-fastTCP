import asyncio
import io
from .utils import Async
from typing import Any, Callable

class BaseSocket:
    timeout = float("inf")
    buffer_size = 1024 * 64

    def __init__(
            self,
            reader: asyncio.StreamReader,
            writer: asyncio.StreamWriter,
            timeout: int | float | None = None,
            buffer_size: int | None = None
    ):
        self.reader = reader
        self.writer = writer

        self.read_lock = asyncio.Lock()
        self.write_lock = asyncio.Lock()

        self.timeout = timeout or self.timeout
        self.buffer_size = buffer_size or self.buffer_size

    async def read(self, size: int, timeout: int | float | None = None):
        async with self.read_lock:
            if timeout is None:
                timeout = self.timeout

            try:
                chunk = await asyncio.wait_for(
                    self.reader.read(size),
                    timeout
                )
            except asyncio.TimeoutError:
                raise ConnectionResetError("超时")

            if not chunk:
                raise ConnectionResetError("连接结束")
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
        # 禁止再往缓冲区写入数据
        if self.writer.is_closing():
            raise BrokenPipeError("连接已经关闭")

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

        self._lock = asyncio.Lock()
        self.hooks: list[
            Callable[[TakeHookSocket], Any]
        ] = [] # 如果是异步代码推荐使用create_task

    async def aclose(self):
        async with self._lock:
            sc = self.writer.is_closing()

            await super().aclose()

        if sc:
            return

        error = None

        for h in self.hooks:
            try:
                await Async(h)(self)
            except BaseException as e:
                error = e

        if error is not None:
            raise error