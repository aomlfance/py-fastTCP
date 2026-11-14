from .unification_socket import Conn
from .context import MsgContext,
from .route import Blueprint
from .msg import ResponseMessage, RequestMessage
from logging import Logger

def log(logger: Logger, message: RequestMessage, res:ResponseMessage):
    logger.info(f"{message.cmd} - {res.status_code}")

async def process_msg(blueprint: Blueprint, conn: Conn logger: Logger):
