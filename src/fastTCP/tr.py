from .frame.socket_ import BaseSocket
from enum import Enum, auto
from .msg import RequestMessage, ResponseMessage, _UnificationMessage
import struct
from .exceptions import ExitSignal

class MsgType(Enum):
    Request = auto()
    Push = auto()
    Response = auto()

TABLE: dict[int, MsgType] = {
    1: MsgType.Request,
    -1: MsgType.Response
}

# class Structure(Protocol):
#     # 何为消息, 就是一个人把数据传给另一个人
#     # 所以消息的主体只有有什么数据
#     # 像HTTP就有method, protocol_version, header, body
#     # 因为用属性可能有歧义, 所以用__getitem__表示可以取数据
#     ...

class Transport:
    def __init__(self, socket: BaseSocket):
        self._socket = socket

    async def receive(self) -> RequestMessage | ResponseMessage:
        tp = await self._socket.readexactly(1)
        tn = struct.unpack("!b", tp)[0]
        t = TABLE[tn]

        hp = await self._socket.readexactly(2)
        hs = struct.unpack("!H", hp)[0]
        hb = await self._socket.readexactly(hs)
        try:
            h = int.from_bytes(hb, "big", signed= True) if t == MsgType.Response else hb.decode()
        except (UnicodeDecodeError, ValueError) as e:
            raise ExitSignal("无法理解的行为") from e

        bp = await self._socket.readexactly(4)
        bs = struct.unpack("!I", bp)[0]
        b = await self._socket.readexactly(bs)

        return RequestMessage(h, b) if t == MsgType.Request else ResponseMessage(h, b)

    async def send_req_msg(self, req_msg: RequestMessage):
        await self._send_message(req_msg)
    
    async def send_res_msg(self, res_msg: ResponseMessage):
        await self._send_message(res_msg)
        
    async def _send_message(self, message: ResponseMessage | RequestMessage):
        message = _UnificationMessage(message)

        self._socket.write(
            message.header +
            struct.pack("!H", len(message.bo)) +
            message.bo +
            struct.pack("!I", len(message.body)) +
            message.body
        )
        
        await self._socket.drain()

    async def aclose(self):
        await self._socket.aclose()