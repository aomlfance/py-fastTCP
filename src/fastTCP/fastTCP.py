import asyncio
from .frame.conn import Conn, Pipe, Producer
from .frame.frame import BaseFrame
from .msg import RequestMessage, ResponseMessage
from .tr import Transport

class Session:
    def __init__(self, conn: Conn):
        self.conn = conn

        self.tr = Transport(conn.socket)

        self.net_dq: asyncio.Queue[asyncio.Future[ResponseMessage]] = asyncio.Queue()


class FastTCP(BaseFrame):
    async def handler(self, conn: Conn):
        session = Session(conn)

        while True:
            msg = await session.tr.receive()

            if isinstance(msg, ResponseMessage):
                if session.net_dq.empty():
                    return

                session.net_dq.get_nowait().set_result(msg)

