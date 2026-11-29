from typing import Any, Callable, Literal, Coroutine, Awaitable, TypeVar
import inspect
import asyncio
from .exceptions import ResultAndCancelled, ExceptionAndCancelled
from ipaddress import IPv6Address, IPv4Address, ip_address
from .logger import logger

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

    def __repr__(self) -> str:
        return f"<{type(self).__qualname__} wrap={self.handler} way={self.way!r}>"

_R = TypeVar("_R")

async def god(core: Coroutine[Any, Any, _R])-> _R:
    """保证一个协程一定结束"""
    # python的Cancel信号是自下而上传递的
    # 即取消事件循环中的所有task
    # task再取消正在等待的协程/task
    # 协程/task再以此类推
    # 所以god应该被用到下游, 一般god不会不知道自己被取消而冒泡CancelledError
    # 也正因如此, 限于CancelledError无法携带数据,
    # 就是我建了一个了类， 哈哈
    cancelled = False
    task_cancelled = False

    task = asyncio.create_task(core)

    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True

    # 在 Python 3.8+ 中，如果 task 被取消，exception() 会抛出 CancelledError
    try:
        exc = task.exception()
    except asyncio.CancelledError:
        task_cancelled = True

    if task_cancelled:
        error = asyncio.CancelledError(f"{task} 被取消")

        if cancelled:
            error.__context__ = asyncio.CancelledError("同时自身也被取消了")

        raise error

    if exc:
        raise exc if not cancelled else ExceptionAndCancelled(exc)
    else:
        return task.result() if not cancelled else ResultAndCancelled(task.result())

class HookManager:
    def __init__(self):
        self.hooks: list[Callable[..., Coroutine]] = []

    def add_sync_event(self, event: Callable[..., Any]):
        return self.add_async_event(Async(event, "clogging"))

    def add_async_event(self, event: Callable[..., Coroutine]):
        self.hooks.append(event)

    async def __call__(self, *args, **kwargs):
        cancelled = False

        for ah in self.hooks:
            try:
                core = ah(*args, **kwargs)
            except TypeError as e:
                logger.warn(f"Type Error参数不匹配: {e}")
                continue

            try:
                await core
            except asyncio.CancelledError:
                cancelled = True
            except BaseException as e:
                logger.warn(f"{ah.__name__ if hasattr(ah, "__name__") else ah} raise {e}")
            else:
                logger.debug(f"{ah.__name__ if hasattr(ah, "__name__") else ah} 如期运行")

        if cancelled:
            raise asyncio.CancelledError