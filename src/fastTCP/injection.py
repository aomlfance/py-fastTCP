from typing import Any, Callable, get_origin, Annotated, get_args

from utils import TempSignature

import inspect
from .context import _Context, Context
import logging
from .utils import Async
from .exceptions import Abort

logger = logging.getLogger(__name__)

async def call_like_route(handler: Callable, long_ctx: dict, short_ctx: dict):
    # 我也不知道要叫什么名字
    try:
        injection_kwargs = await inject(long_ctx, short_ctx, inspect.signature(handler))

        return await Async(handler)(**injection_kwargs)
    except Abort as e:
        return e.response

class Depend(TempSignature):
    ...

def get_depend_caller(annotation: Any) -> None | Callable:
    if get_origin(annotation) != Annotated:
        return None

    args = get_args(annotation)

    if len(args) != 2:
        return None

    depend = args[1]

    if not isinstance(depend, Depend):
        return None

    return depend

class LongContext(dict):
    ...

class ShortContext(dict):
    ...

async def inject_one(param: inspect.Parameter, long_ctx: dict, short_ctx: dict):
    # 注入需要什么吗
    # 1.是先查上下文
    # 2.是在是否要提供同名提供者
    # 3.类型判断
    # --先查参数名--

    if param.annotation == LongContext:
        return long_ctx
    elif param.annotation == ShortContext:
        return short_ctx

    caller = get_depend_caller(param.annotation)
    if not caller:
        raise TypeError("Type comments that cannot be parsed.")

    return await call_like_route(caller, long_ctx, short_ctx)

async def inject(long_ctx: dict, short_ctx: dict, sig: inspect.Signature):
    # 有意思的是inject注入的必要因素, 不是一定是路由
    # 只要route可以被查签名即可, 是不关心运行的
    # 但注入肯定是要运行的, 不过message是否要以参数传入存疑
    # 有意思的是路由的签名是指向原handler的, 但__call__确需要context, supplier...
    # 实际上是我们吧怎么逻辑搞混了, 是路由的call就包括了注入.
    # 那就是route是对原handler注入, 在调用原handler.
    # 既然签名不是route本身的(会降低可读), 所以直接传入签名不就好了
    kwargs = {}

    for param in sig.parameters.values():
        kwargs[param.name] = await inject_one(param, long_ctx, short_ctx)

    return kwargs
