import asyncio

import pytest

from src.fastTCP.context import ReadWriteLock, _Territory, _Pack

# ============================================================
# fixtures
# ============================================================

@pytest.fixture
def lock() -> ReadWriteLock:
    f = ReadWriteLock()
    f["r"] = "apple"
    return f


@pytest.fixture
def territory(lock: ReadWriteLock) -> _Territory:
    return lock._territories["r"]


# ============================================================
# 基础互斥
# ============================================================

async def test_reader_receives_fruit(lock):
    async with lock.read("r") as fruit:
        assert fruit == "apple"


async def test_writer_receives_territory(lock):
    async with lock.take_write("r") as t:
        assert isinstance(t, _Territory)
        assert t.fruit == "apple"


async def test_single_reader_holds_after_exit(lock, territory):
    async with lock.read("r"):
        assert territory.board.locked()
        assert territory.pack is not None
        assert territory.pack.count == 1

    # 懒释放：退出后 board 仍被 pioneer 持有，pack 未 evict
    assert territory.board.locked()
    assert territory.pack.count == 0
    assert not territory.pack._evicted

    async with lock.take_write("r"):
        assert territory.board.locked()
        assert territory.pack is None
    assert not territory.board.locked()


async def test_two_readers_share_pack(lock, territory):
    a_in, b_in, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
    packs: dict[str, _Pack] = {}

    async def reader(name: str, ev: asyncio.Event):
        async with lock.read("r"):
            packs[name] = territory.pack
            ev.set()
            await release.wait()

    ta = asyncio.create_task(reader("a", a_in))
    await a_in.wait()
    tb = asyncio.create_task(reader("b", b_in))
    await b_in.wait()

    assert packs["a"] is packs["b"]
    assert territory.pack.count == 2

    release.set()
    await asyncio.gather(ta, tb)
    assert territory.board.locked()  # 懒释放


async def test_writer_exclusive(lock, territory):
    async with lock.take_write("r"):
        assert territory.board.locked()
        assert territory.pack is None
    assert not territory.board.locked()


# ============================================================
# 读写互斥
# ============================================================

async def test_writer_waits_for_reader(lock, territory):
    r_in, r_out, w_in = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def reader():
        async with lock.read("r"):
            r_in.set()
            await r_out.wait()

    async def writer():
        await r_in.wait()
        async with lock.take_write("r"):
            w_in.set()

    rt = asyncio.create_task(reader())
    wt = asyncio.create_task(writer())
    await r_in.wait()
    old_pack = territory.pack          # ← 保存 writer 进入前的 pack
    assert old_pack is not None

    await asyncio.sleep(0.01)          # 让 writer 完成 evict + pack=None 并排队
    assert not w_in.is_set()           # writer 还阻塞在 board 上
    assert old_pack._evicted           # ← 旧 pack 已被淘汰
    assert territory.pack is None      # ← 路标已清（截断已生效）

    r_out.set()
    await asyncio.wait_for(w_in.wait(), timeout=1.0)
    await asyncio.gather(rt, wt)

async def test_reader_waits_for_writer(lock, territory):
    w_in, w_out, r_in = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def writer():
        async with lock.take_write("r"):
            w_in.set()
            await w_out.wait()

    async def reader():
        await w_in.wait()
        async with lock.read("r"):
            r_in.set()

    wt = asyncio.create_task(writer())
    rt = asyncio.create_task(reader())
    await w_in.wait()
    await asyncio.sleep(0.01)
    assert not r_in.is_set()

    w_out.set()
    await asyncio.wait_for(r_in.wait(), timeout=1.0)
    await asyncio.gather(wt, rt)


async def test_sequence_r_w_r_w(lock):
    order = []

    async def r():
        async with lock.read("r"):
            order.append("R")

    async def w():
        async with lock.take_write("r"):
            order.append("W")

    await r()
    await w()
    await r()
    await w()
    assert order == ["R", "W", "R", "W"]


# ============================================================
# 懒释放
# ============================================================

async def test_lazy_release_reuse_pack(lock, territory):
    async with lock.read("r"):
        pass
    p1 = territory.pack
    assert territory.board.locked()

    async with lock.read("r"):
        pass
    assert territory.pack is p1
    assert territory.board.locked()

    async with lock.take_write("r"):
        pass
    assert not territory.board.locked()


async def test_evict_empty_pack_releases(lock, territory):
    async with lock.read("r"):
        pass
    assert territory.board.locked()

    async with lock.take_write("r"):
        assert territory.board.locked()
    assert not territory.board.locked()

async def test_evict_active_pack_release_by_last_member(lock, territory):
    r_in, r_out, w_in = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def reader():
        async with lock.read("r"):
            r_in.set()
            await r_out.wait()

    async def writer():
        await r_in.wait()
        async with lock.take_write("r"):
            w_in.set()

    rt = asyncio.create_task(reader())
    wt = asyncio.create_task(writer())
    await r_in.wait()
    old_pack = territory.pack          # ← 保存
    await asyncio.sleep(0.01)
    assert old_pack._evicted           # ← 断言旧 pack
    assert territory.pack is None

    r_out.set()
    await asyncio.wait_for(w_in.wait(), timeout=1.0)
    await asyncio.gather(rt, wt)
    assert not territory.board.locked()

# ============================================================
# 异常 / 取消
# ============================================================

async def test_exception_in_reader_releases(lock, territory):
    with pytest.raises(ValueError, match="boom"):
        async with lock.read("r"):
            raise ValueError("boom")

    assert territory.pack.count == 0
    assert territory.board.locked()  # 懒释放

    async with lock.take_write("r"):
        pass
    assert not territory.board.locked()


async def test_cancel_reader_does_not_leak(lock, territory):
    started, release = asyncio.Event(), asyncio.Event()

    async def reader():
        async with lock.read("r"):
            started.set()
            await release.wait()

    rt = asyncio.create_task(reader())
    await started.wait()
    rt.cancel()
    with pytest.raises(asyncio.CancelledError):
        await rt

    assert territory.pack.count == 0
    assert territory.board.locked()  # 懒释放

    async with lock.take_write("r"):
        pass
    assert not territory.board.locked()


async def test_dead_pack_rebuild_no_avalanche(lock, territory):
    """pioneer 被外部取消：新成员重建 pack，不雪崩"""
    holder_in, holder_out = asyncio.Event(), asyncio.Event()

    async def holder():
        async with territory.board:
            holder_in.set()
            await holder_out.wait()

    ht = asyncio.create_task(holder())
    await holder_in.wait()

    async def blocking_reader():
        async with lock.read("r"):
            pass

    rt = asyncio.create_task(blocking_reader())
    await asyncio.sleep(0.01)

    p1 = territory.pack
    assert p1 is not None
    assert not p1.pioneer.done()

    # 外部取消 pioneer
    p1.pioneer.cancel()
    await asyncio.sleep(0.01)
    assert p1.pioneer.cancelled()
    assert p1.run  # 属性覆盖 pioneer.cancelled()

    # 原成员被连带取消（预期行为）
    with pytest.raises(asyncio.CancelledError):
        await rt

    holder_out.set()
    await ht

    # 新成员重建 pack，不雪崩
    async with lock.read("r"):
        assert territory.pack is not p1
        assert not territory.pack.pioneer.cancelled()


# ============================================================
# account 的同步截断约束
# ============================================================

async def test_account_truncates_synchronously(lock, territory):
    """evict() + pack=None 必须同步执行，writer 排队期间新 join 看不到旧 pack"""
    r_in, r_out = asyncio.Event(), asyncio.Event()

    async def reader():
        async with lock.read("r"):
            r_in.set()
            await r_out.wait()

    rt = asyncio.create_task(reader())
    await r_in.wait()
    old_pack = territory.pack
    assert old_pack is not None

    async def writer():
        async with lock.take_write("r"):
            pass

    wt = asyncio.create_task(writer())
    await asyncio.sleep(0.01)  # 让 writer 完成 evict + pack=None 并挂起在 board

    # 此刻旧 pack 被淘汰，路标已清；writer 仍阻塞在 board
    assert old_pack._evicted
    assert territory.pack is None

    # 新 join 进来创建新 pack，排到 writer 后面
    async def new_reader():
        async with lock.read("r"):
            assert territory.pack is not old_pack
            assert not territory.pack.pioneer.cancelled()

    r_out.set()
    await asyncio.wait_for(
        asyncio.gather(wt, asyncio.create_task(new_reader())),
        timeout=2.0,
    )
    await rt


# ============================================================
# 容器接口
# ============================================================

async def test_contains_and_delitem(lock):
    assert "r" in lock
    del lock["r"]
    assert "r" not in lock


def test_setitem_duplicate_key_raises(lock):
    with pytest.raises(KeyError, match="r 已经存在"):
        lock["r"] = "banana"


def test_setitem_wraps_fruit(lock):
    lock["x"] = {"payload": 42}
    t = lock._territories["x"]
    assert isinstance(t, _Territory)
    assert t.fruit == {"payload": 42}
    assert t.pack is None


# ============================================================
# 参数化：按序并发发起，全部串行完成
# ============================================================

@pytest.mark.parametrize(
    "scenario",
    [
        ["R", "R", "W", "R", "W"],
        ["W", "R", "R", "W"],
        ["R", "W", "W", "R"],
        ["W", "W", "R", "R", "W"],
    ],
    ids=lambda s: "".join(s),
)
async def test_scenario_serializes(lock, scenario):
    events = [asyncio.Event() for _ in range(len(scenario))]
    order: list[int] = []

    async def run(idx: int, kind: str):
        if idx > 0:
            await events[idx - 1].wait()
        if kind == "R":
            async with lock.read("r"):
                order.append(idx)
                events[idx].set()
                await asyncio.sleep(0)     # 给后续 writer 一个 evict 窗口
        else:
            async with lock.take_write("r"):
                order.append(idx)
                events[idx].set()

    tasks = [asyncio.create_task(run(i, k)) for i, k in enumerate(scenario)]
    # 不再同步 events[0].set() —— 由 run(0) 在 append 后自行设置
    await asyncio.wait_for(asyncio.gather(*tasks), timeout=3.0)
    assert order == list(range(len(scenario)))