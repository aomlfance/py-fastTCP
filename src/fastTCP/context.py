import asyncio
from annotationlib import get_annotations
from contextlib import asynccontextmanager
from ipaddress import IPv4Address, IPv6Address
from typing import Any, dataclass_transform, Awaitable, Protocol, AsyncGenerator


def _get_default_value(cls: type, name: str, declaration: dict):
    if name in declaration:
        return declaration[name]
    elif name in vars(cls):
        return vars(cls)[name]
    else:
        raise TypeError("不知道怎么选择值", cls, name, declaration)

@dataclass_transform()
class SpecialDict(dict):
    def __init__(self, **kwargs):

        for n, a in get_annotations(type(self)).items():
            setattr(self, n, _get_default_value(type(self), n, kwargs))

        super().__init__()

class ConnContext(SpecialDict):
    peer_name: IPv4Address | IPv6Address
    sock_name: IPv4Address | IPv6Address

class _Pack:
    def __init__(self, territory: _Territory):
        self.territory = territory
        self.pioneer = asyncio.create_task(territory.board.acquire())
        self.count = 0
        self._evicted = False
        self._run = False

    @property
    def run(self):
        return self._run or self.pioneer.cancelled()

    def is_panic(self):
        return self.count == 1 and self._evicted

    def evict(self):
        if self._evicted:
            return
        else:
            self._evicted = True

        if self.count == 0:
            self.run_away()

    def run_away(self):
        if self._run:
            return
        else:
            self._run = True

        if not self.pioneer.done():
            self.pioneer.cancel()
        if self.pioneer.done() and not self.pioneer.cancelled():
            self.territory.board.release()

class _Territory:
    def __init__(self, fruit: Any):
        self.board = asyncio.Lock()
        self.pack : None | _Pack = None
        self.fruit = fruit

class Territory(Protocol):
    fruit: Any

class _NonDataDescriptor(Protocol):
    def __get__(self, instance , owner): ...

class OnlySee(Protocol):
    fruit: _NonDataDescriptor

class _Forest:
    def __init__(self):
        self._territories: dict[str, _Territory] = {}

    @asynccontextmanager
    async def join(self, territory_name: str) -> AsyncGenerator[OnlySee, Any]:
        territory = self._territories[territory_name]

        if not territory.pack or territory.pack.run:
            pack = _Pack(territory)
            territory.pack = pack
        else:
            pack = territory.pack

        pack.count += 1

        try:
            await pack.pioneer

            yield territory.fruit
        finally:
            if pack.is_panic():
                pack.run_away()

            pack.count -= 1

    @asynccontextmanager
    async def account(self, territory_name: str) -> AsyncGenerator[Territory, Any]:
        territory = self._territories[territory_name]

        if territory.pack:
            territory.pack.evict()

        territory.pack = None

        async with territory.board:
            yield territory

    def __contains__(self, item: str):
        return item in self._territories

    def __setitem__(self, key: str, value: Any):
        if key in self:
            raise KeyError(f"{key} 已经存在")
        self._territories[key] = _Territory(value)

    def __delitem__(self, key: str):
        del self._territories[key]

class ReadWriteLock(_Forest):
    def read(self, key: str):
        return self.join(key)

    def take_write(self, key: str):
        return self.account(key)

class MsgContext[Msg](SpecialDict):
    request: Msg | BaseException
    _result: Any = None

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        self._fright = False

    def panic(self):
        self._fright = True

    @property
    def result(self):
        if self._fright:
            raise RuntimeError("已经进入惊慌状态.")
        return self._result

CTX = tuple[MsgContext, ConnContext]