from asyncio import Lock, CancelledError, Future, get_running_loop
from contextlib import asynccontextmanager

class SplicingEvent:
    # 这个Event直接自己写, 因为原生Event不支持转移fut
    def __init__(self):
        self.waiters: set[Future[None] | "SplicingEvent"] = set()
        self._value: bool = False

    def set(self):
        if not self._value:
            self._value = True

            for f in self.waiters:
                if isinstance(f, SplicingEvent):
                    f.set()
                elif not f.done():
                    f.set_result(None)

            self.waiters.clear()

    def is_set(self):
        return self._value

    def clear(self):
        self._value = False

    async def wait(self):
        if self._value:
            return

        fut = get_running_loop().create_future()
        self.waiters.add(fut)

        try:
            await fut
        except:
            self.waiters.remove(fut)
            raise


    def receive(self, event: "SplicingEvent"):
        if self._value:
            event.set()
            del event
        else:
            self.waiters.add(event)

class PublicInt:
    __slots__ = ("num", )

    def __init__(self):
        self.num: int = 0

class PublicLock:
    __slots__ = ("lock", )

    def __init__(self):
        self.lock: Lock | None = None

class Group:
    def __init__(self):
        self.pioneer = SplicingEvent()

        self.header_lived = True

        self.end = get_running_loop().create_future()

        self.p_count = PublicInt()
        self.p_lock = PublicLock()

class A:
    def __init__(self):
        self.next: Group | A | None = None

def transfer(orig: Group, goto: Group):
    orig.p_lock = goto.p_lock
    orig.end = goto.end
    goto.p_count.num += orig.p_count.num
    orig.p_count = goto.p_count
    goto.pioneer.receive(orig.pioneer)
    orig.pioneer = goto.pioneer

class Rule:
    def __init__(self):
        self.now: Group | A = A()
        self.lock = Lock()

    @asynccontextmanager
    async def join(self):
        if isinstance(self.now, Group):
            g = self.now
        else:
            g = Group()

            self.now.next = g
            self.now = g

            try:
                await self.lock.acquire()
            except CancelledError:
                g.header_lived = False
                raise
            else:
                g.pioneer.set()
                g.p_lock.lock = self.lock

        g.p_count.num += 1

        try:
            await g.pioneer.wait()
            yield

        finally:
            g.p_count.num -= 1

            if not g.p_count.num and self.now is not g:

                if g.p_lock.lock is not None:
                    g.p_lock.lock.release()

                g.end.set_result(None)

    @asynccontextmanager
    async def account(self):
        last = self.now

        a = A()

        same = isinstance(last, A)

        if same:
            last.next = a
        else:
            if not last.p_count.num and not last.end.done():
                self.lock.release()

        self.now = a

        try:
            await self.lock.acquire()
        except CancelledError:
            if not same and isinstance(a.next, Group):
                transfer(a.next, last)

            last.next = a.next

            if a.next is None:
                self.now = last

            raise

        if not same and last.p_count.num:
            last.pioneer.set()

            try:
                await last.end
            except CancelledError:
                last.p_lock.lock = self.lock

                if isinstance(a.next, Group):
                    transfer(a.next, last)

                raise

        try:
            yield
        finally:
            if isinstance(a.next, Group) and not a.next.header_lived and a.next.p_count.num:
                a.next.p_lock.lock = self.lock
                a.next.pioneer.set()
            else:
                self.lock.release()