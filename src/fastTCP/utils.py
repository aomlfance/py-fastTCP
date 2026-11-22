from typing import Any, Callable, Literal, Coroutine
import inspect
import asyncio
from warnings import warn
from ipaddress import IPv6Address, IPv4Address, ip_address

OrigAddress = tuple[str, ...] | str | None
Address = IPv4Address | IPv6Address | str | None

def get_address(w: asyncio.StreamWriter) -> tuple[Address, Address]:
    os: OrigAddress = w.get_extra_info("sockname")
    op: OrigAddress = w.get_extra_info("peername")

    if isinstance(os, tuple) and isinstance(op, tuple):
        return ip_address(os[0]), ip_address(op[0])
    elif not isinstance(os, tuple) and not isinstance(op, tuple):
        return os, op
    else:
        raise AssertionError("无法理解的地址")

def name(obj: Any) -> str:
    return obj.__name__ if hasattr(obj, "__name__") else str(obj)

def short_name(obj: Any):
    return repr(obj) if len(repr(obj)) < 12 else repr(obj)[:12]

async def _clear(obj: dict):
    for n, o in obj.items():
        if hasattr(o, "aclose") and callable(o.aclose):
            handler = o.aclose
        elif hasattr(o, "close") and callable(o.aclose):
            handler = Async(o.aclose, "clogging")
        else:
            continue
        try:
            await handler()
        except (OSError, IOError, BrokenPipeError, ConnectionResetError) as e:
            warn(f"在释放 {n} 错误: {e}")

    obj.clear()

class TempSignature:
    """支持缓存签名"""
    def __init__(self, handler: Callable):
        self.handler = self.__wrapped__ = handler
        self._sig = None

    @property
    def __signature__(self):
        if self._sig is None:
            self._sig = inspect.signature(self.handler)
        return self._sig

    def __call__(self, *args, **kwargs):
        return self.handler(*args, **kwargs)

class Async:
    def __init__(self, handler: Callable, way: Literal["clogging", "thread_pool"] = "thread_pool"):
        """
        将函数包装为异步
        :param handler: 原函数
        """
        self.handler = self.__wrapped__ = handler
        self.way = way

    @property
    def __signature__(self):
        return inspect.signature(self.handler)

    async def __call__(self, *args, **kwargs):
        if inspect.iscoroutinefunction(inspect.unwrap(self.handler)):
            return await self.handler(*args, **kwargs)
        else:
            if self.way == "thread_pool":
                return await asyncio.to_thread(self.handler, *args, **kwargs)
            else:
                return self.handler(*args, **kwargs)

class TaskProducer:
    def __init__(self, producer: Callable[..., Coroutine]):
        self.producer =  self.__wrapped__ = producer

    async def __call__(self, *args, **kwargs):
        asyncio.create_task(self.producer(*args, **kwargs))