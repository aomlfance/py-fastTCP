# test_lock.py
import asyncio
import pytest
from src.fastTCP.lock import Rule


@pytest.mark.asyncio
async def test_basic_mutual_exclusion():
    lock = Rule()
    state = {"readers": 0, "writers": 0}
    violations = 0

    async def reader():
        nonlocal violations
        async with lock.join():
            state["readers"] += 1
            if state["writers"] > 0: violations += 1
            await asyncio.sleep(0.001)
            state["readers"] -= 1

    async def writer():
        nonlocal violations
        async with lock.account():
            state["writers"] += 1
            if state["readers"] > 0 or state["writers"] > 1: violations += 1
            await asyncio.sleep(0.005)
            state["writers"] -= 1

    tasks = [reader() for _ in range(10)] + [writer() for _ in range(5)]
    await asyncio.wait_for(asyncio.gather(*tasks), timeout=2.0)

    assert violations == 0, "违反了互斥原则！"


@pytest.mark.asyncio
async def test_writer_fifo():
    lock = Rule()
    order = []

    async def writer(name):
        async with lock.account():
            order.append(name)
            await asyncio.sleep(0.01)

    async with lock.join():
        t1 = asyncio.create_task(writer("W1"))
        await asyncio.sleep(0.01)
        t2 = asyncio.create_task(writer("W2"))
        await asyncio.sleep(0.01)
        t3 = asyncio.create_task(writer("W3"))
        await asyncio.sleep(0.01)

    await asyncio.wait_for(asyncio.gather(t1, t2, t3), timeout=2.0)
    assert order == ["W1", "W2", "W3"], "写者未按 FIFO 顺序执行！"


@pytest.mark.asyncio
async def test_cancel_writer():
    lock = Rule()
    order = []

    async def writer(name):
        async with lock.account():
            order.append(name)

    async with lock.join():
        t1 = asyncio.create_task(writer("W1"))
        await asyncio.sleep(0.01)
        t2 = asyncio.create_task(writer("W2"))
        await asyncio.sleep(0.01)
        t3 = asyncio.create_task(writer("W3"))
        await asyncio.sleep(0.01)

        t2.cancel()  # 取消中间的写者

    await asyncio.wait_for(asyncio.gather(t1, t3, return_exceptions=True), timeout=2.0)
    assert order == ["W1", "W3"], "写者取消后链表未能正确摘除！"


@pytest.mark.asyncio
async def test_cancel_dead_group_revival():
    """写者可怜死群机制测试。"""
    lock = Rule()
    order = []

    async def reader(name):
        async with lock.join():
            order.append(name)
            await asyncio.sleep(0.01)

    t_r1 = asyncio.create_task(reader("R1"))
    await asyncio.sleep(0.01)
    t_r1.cancel()  # R1 作为群头被取消，死群诞生
    await asyncio.sleep(0.01)

    t_r2 = asyncio.create_task(reader("R2"))
    await asyncio.sleep(0.01)

    async def writer():
        async with lock.account():
            order.append("W")

    t_w1 = asyncio.create_task(writer())

    await asyncio.wait_for(asyncio.gather(t_r2, t_w1, return_exceptions=True), timeout=2.0)
    assert "R2" in order, "死群里的幸存者没有被写者唤醒！"