from annotationlib import get_annotations
from ipaddress import IPv4Address, IPv6Address
from typing import Any, dataclass_transform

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