from typing import Callable, TYPE_CHECKING, Any
from dataclasses import dataclass
from enum import IntEnum
from warnings import warn
from injection import call_like_route

if TYPE_CHECKING:
    from .context import ConnContext, MsgContext

class Level(IntEnum):
    NoMatterWhat = 2
    AnyResult = 1
    NoneResult = 0

@dataclass
class Ring:
    level: Level
    caller: Callable

type Chain = list[Ring]

def work_out_level(result: Any) -> Level:
    if result is None:
        return Level.NoneResult
    elif not isinstance(result, BaseException):
        return Level.AnyResult
    else:
        return Level.NoMatterWhat

async def go_through_chain(
    ctxs: tuple[ConnContext, MsgContext],
    chain: Chain
):
    msg_ctx = ctxs[1]

    for r in chain:
        level = work_out_level(msg_ctx.result)

        if not (level <= r.level):
            continue

        try:
            res = await call_like_route(r.caller, *ctxs)

            if res is not None and level != Level.NoMatterWhat:
                msg_ctx._result = res
        except BaseException as e:
            # 必须保证所有Wrong level ring被调用
            # 由于这里上链会增加语义错误, 所以不处理
            # 直接覆盖
            if isinstance(msg_ctx.result, BaseException):
                warn(f"原来的错误被覆盖 {e} -> {msg_ctx.result}")
            msg_ctx._result = e

    if isinstance(msg_ctx.result, BaseException):
        raise msg_ctx.result