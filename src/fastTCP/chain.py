from typing import Callable, TYPE_CHECKING, Any, Iterable
from dataclasses import dataclass
from enum import IntEnum
from warnings import warn
from .injection import call_like_route

if TYPE_CHECKING:
    from .context import ConnContext, MsgContext

class Level(IntEnum):
    Any = 2
    HaveResult = 1
    NoneResult = 0

@dataclass
class Ring:
    lintel: Level
    caller: Callable

type Chain = list[Ring]

def work_out_height(result: Any) -> Level:
    if result is None:
        return Level.NoneResult
    elif not isinstance(result, BaseException):
        return Level.HaveResult
    else:
        return Level.Any

async def go_through_chain(
    ctxs: tuple[ConnContext, MsgContext],
    chain: Iterable[Ring]
):
    msg_ctx = ctxs[1]

    for r in chain:
        young_height = work_out_height(msg_ctx.result)

        if young_height > r.lintel:
            continue

        try:
            res = await call_like_route(r.caller, *ctxs)
            old_height = work_out_height(res)

            if old_height < young_height:
                warn("must not converge")
            else:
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