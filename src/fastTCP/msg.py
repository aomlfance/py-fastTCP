from dataclasses import dataclass
from struct import pack

@dataclass
class RequestMessage:
    cmd: str
    body: bytes

@dataclass
class ResponseMessage:
    status_code : int
    body: bytes

class _UnificationMessage:
    def __init__(self, message_: ResponseMessage | RequestMessage):
        self.header = pack("!b", -1 if isinstance(message_, ResponseMessage) else 1)
        self.bo = message_.cmd.encode() if isinstance(message_, RequestMessage) else message_.status_code.to_bytes(10, signed=True)
        self.body = message_.body
