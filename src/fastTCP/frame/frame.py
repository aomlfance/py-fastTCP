from abc import ABC, abstractmethod
from .conn import Conn, ConnTable
from typing import Coroutine, Literal
import asyncio
import logging

logger = logging.getLogger(__name__)

class BaseFrame(ABC):
    # 在这里需要理解socket的本质
    # 这里论述一下, 因为以下要统一, 并且server client也是有一个共同的基
    # server占一个socket用来接受连接, 再把该连接剥离为一个socket即(>2). 不过内核中我们维护connection(管道的语义)
    # client是直接占一个fd来连接, 不用剥离(也可以说已经剥离了)
    # server与client都只是基于socket再吧了吧里的
    def __init__(self):
        super().__init__()

        self.conn_table = ConnTable()

    @abstractmethod
    def handler(self, conn: Conn, end: Literal["connect", "listen"]) -> Coroutine:
        ...

    async def serve_forever(self, *args, **kwargs):
        async with await asyncio.start_server(
                (
                        lambda r, w:
                        self.handler(
                            self.conn_table.add_conn(r, w),
                            "listen"
                        )
                ),  # -> Core
                *args, **kwargs
        ) as server:
            await server.serve_forever()

    async def connect(self, *args, **kwargs) -> Conn:
        r, w = await asyncio.open_connection(*args, **kwargs)

        conn = self.conn_table.add_conn(r, w)

        task = asyncio.create_task(self.handler(conn, "connect"))

        return conn
