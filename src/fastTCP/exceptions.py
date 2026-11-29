import asyncio
from typing import TYPE_CHECKING, Any
from dataclasses import dataclass

if TYPE_CHECKING:
    from .msg import ResponseMessage

class ExitSignal(BaseException):
    """退出信号, 致命性"""
    pass

class FINExit(ExitSignal):
    pass

class RSTExit(ExitSignal):
    pass

class Abort(Exception):
    def __init__(self, res: ResponseMessage):
        self.response = res

class ResultAndCancelled(asyncio.CancelledError):
    def __init__(self, result: Any):
        self.result = result

class ExceptionAndCancelled(asyncio.CancelledError):
    def __init__(self, exc: BaseException):
        self.exc = exc

@dataclass
class StatusCode:
    code: int