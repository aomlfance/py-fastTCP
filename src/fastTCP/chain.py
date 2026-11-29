from typing import TYPE_CHECKING, Iterable, Callable

from .injection import inject_to_call
from .exceptions import Abort

if TYPE_CHECKING:
    from .context import ConnContext, MsgContext

async def go_through_chain(
    ctxs: tuple[ConnContext, MsgContext],
    chain: Iterable[Callable]
):
    # 链的行为:
    # 在异步中拒绝关闭是不被怒许行为
    # 我们必须保证协程快点关闭
    # 要注意的点:
    # CancelledError是赶紧给我关的意思!
    # 对于流程结束再退出是自己应用的问题
    # 如果对于一个流程他的执行本身不清晰, 那么这个流程本身就不可信
    msg_ctx = ctxs[1]

    for h in chain:
        try:
            res = await inject_to_call(h, *ctxs)
        except Abort as e:
            msg_ctx._result = e.response
            return

        msg_ctx._result = res