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

def retry(times=3):
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            t = 0
            while True:
                try:
                    func(*args, **kwargs)
                except Exception:
                    if t == times:
                        raise
                t += 1
        return wrapper
    return decorator