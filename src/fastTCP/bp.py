from functools import wraps
from typing import Callable

class Blueprint:
    def __init__(self):
        self.table: dict[str, Callable] = {}

    def route(self, cmd: str):

        def decorator(func):
            self.table[cmd] = func
            return func

        return decorator

    def query(self, cmd: str) -> Callable | None:
        return self.table.get(cmd)