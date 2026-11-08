from .socket_ import _Socket
from .context import _Context
from .route import Blueprint
from .msg import ResponseMessage, RequestMessage
from logging import Logger

def log(logger: Logger, message: RequestMessage, res:ResponseMessage):
    logger.info(f"{message.cmd} - {res.status_code}")

async def process_msg(blueprint: Blueprint, long_ctx: dict, socket: _Socket, logger: Logger):
    short_ctx = {}

    message = await socket.receive()

    short_ctx["__message__"] = message

    res = await blueprint.get_chain(message.cmd)(long_ctx, short_ctx, message)

    await socket.response(res)

    log(logger, message, res)