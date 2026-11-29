import asyncio
from typing import Callable, TYPE_CHECKING, Any, Iterable
from dataclasses import dataclass
from enum import IntEnum
from warnings import warn

from .exceptions import ResultAndCancelled, ExceptionAndCancelled
from .injection import inject_to_call
from .logger import logger
from .utils import god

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
    cancelled = False

    msg_ctx = ctxs[1]

    def cancel():
        nonlocal cancelled
        cancelled = True

    def panic(exc: BaseException):
        msg_ctx.panic()
        logger.exception(exc)

    for r in chain:
        young_height = work_out_height(msg_ctx.result)

        if young_height > r.lintel:
            continue

        try:
            res = await god(inject_to_call(r.caller, *ctxs))
        except ResultAndCancelled as e:
            res = e.result

            cancel()
        except ExceptionAndCancelled as e:
            e.add_note(f"在 {chain} 的 {r} 引发的.")
            panic(e)

            cancel()

            continue
        except asyncio.CancelledError as e:
            raise AssertionError("预期中task不应该被取消") from e
        except BaseException as e:
            e.add_note(f"在 {chain} 的 {r} 引发的.")
            panic(e)

            continue

        old_height = work_out_height(res)

        if old_height < young_height:
            warn("must not converge")
        else:
            msg_ctx._result = res

    if cancelled:
        raise asyncio.CancelledError