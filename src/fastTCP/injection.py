from typing import Callable
import inspect
from .context import MsgContext, ConnContext
from .utils import Async

async def inject_to_call(handler: Callable, long_ctx: ConnContext, short_ctx: MsgContext):
    injection_kwargs = await inject(long_ctx, short_ctx, inspect.signature(handler))

    return await Async(handler)(**injection_kwargs)

async def inject_one(param: inspect.Parameter, long_ctx: ConnContext, short_ctx: MsgContext):
    if param.annotation == ConnContext:
        return long_ctx
    elif param.annotation == MsgContext:
        return short_ctx

    raise TypeError("无法理解的行为")

async def inject(long_ctx: ConnContext, short_ctx: MsgContext, sig: inspect.Signature):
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
