from .socket_ import _Socket
from .context import MsgContext, ConnContext
from .route import Blueprint
from .msg import ResponseMessage, RequestMessage
from logging import Logger

def log(logger: Logger, message: RequestMessage, res:ResponseMessage):
    logger.info(f"{message.cmd} - {res.status_code}")

async def process_msg(blueprint: Blueprint, long_ctx: ConnContext, socket: _Socket, logger: Logger):
    request = await socket.receive()

    short_ctx: MsgContext[RequestMessage] = MsgContext(request= request)

    res = await blueprint.get_chain(request.cmd)(long_ctx, short_ctx)

    await socket.response(res)

    log(logger, request, res)