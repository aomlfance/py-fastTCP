from typing import Literal, TypeVar

_T = TypeVar("_T", bound=Literal)

def a(b: _T) -> dict[_T, str]:
    return {}

a(Literal["d"])[1] = 1