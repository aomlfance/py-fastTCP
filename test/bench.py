import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import asyncio
import time
import random
import statistics
import gc
from contextlib import asynccontextmanager

from src.fastTCP.lock import Rule


# ============================================================
# 对照组：asyncio.Condition 实现的传统读写锁
# ============================================================
class CondRWLock:
    def __init__(self):
        self._cond = asyncio.Condition()
        self._readers = 0
        self._writers = 0
        self._write_waiters = 0

    @asynccontextmanager
    async def join(self):
        async with self._cond:
            while self._writers > 0 or self._write_waiters > 0:
                await self._cond.wait()
            self._readers += 1
        try:
            yield
        finally:
            async with self._cond:
                self._readers -= 1
                if self._readers == 0:
                    self._cond.notify_all()

    @asynccontextmanager
    async def account(self):
        async with self._cond:
            self._write_waiters += 1
            while self._writers > 0 or self._readers > 0:
                await self._cond.wait()
            self._write_waiters -= 1
            self._writers += 1
        try:
            yield
        finally:
            async with self._cond:
                self._writers -= 1
                self._cond.notify_all()


# ============================================================
# 吞吐量测试（跑 N 次取中位数）
# ============================================================
async def _run_throughput_once(lock_obj, readers_count, writers_count, ops):
    async def reader():
        for _ in range(ops):
            async with lock_obj.join():
                pass

    async def writer():
        for _ in range(ops):
            async with lock_obj.account():
                pass

    tasks = [asyncio.create_task(reader()) for _ in range(readers_count)]
    tasks += [asyncio.create_task(writer()) for _ in range(writers_count)]

    start = time.perf_counter()
    await asyncio.gather(*tasks)
    return time.perf_counter() - start


async def run_throughput(lock_cls, readers, writers, ops, repeats=3):
    times = []
    for _ in range(repeats):
        gc.collect()
        times.append(await _run_throughput_once(lock_cls(), readers, writers, ops))
    return statistics.median(times)


# ============================================================
# 取消风暴单次
# ============================================================
async def _run_cancel_storm_once(lock_obj, n, shuffle, settle_rounds=20):
    gc.collect()
    start = time.perf_counter()

    # 1. 写者占住底层锁
    lock_task = asyncio.create_task(lock_obj.account().__aenter__())
    await asyncio.sleep(0.001)

    # 2. 创建 n 个读者
    tasks = [asyncio.create_task(lock_obj.join().__aenter__()) for _ in range(n)]

    # 3. 让所有读者真正挂起到等待队列（关键：不能只 sleep 一次）
    for _ in range(settle_rounds):
        await asyncio.sleep(0)

    # 4. 按顺序或随机顺序取消 95%
    order = list(range(n))
    if shuffle:
        random.shuffle(order)
    for i in order:
        if i % 20 != 0:
            tasks[i].cancel()

    # 5. 等待清理完成
    await asyncio.gather(*tasks, return_exceptions=True)

    # 6. 释放写者
    lock_task.cancel()
    try:
        await lock_task
    except asyncio.CancelledError:
        pass

    return time.perf_counter() - start


async def run_cancel_storm(lock_cls, n, shuffle, repeats=5):
    times = []
    for _ in range(repeats):
        gc.collect()
        times.append(await _run_cancel_storm_once(lock_cls(), n, shuffle))
    return statistics.median(times)


# ============================================================
# 主入口
# ============================================================
async def main():
    print("=" * 72)
    print("🚀 FastTCP 读写锁性能基准测试 (增强版)")
    print(f"Python 版本: {sys.version.split()[0]}")
    print("=" * 72)

    gc_was_enabled = gc.isenabled()
    gc.disable()  # 关闭自动 GC，避免尖刺污染耗时；每轮手动 collect
    try:
        # ---------- [1][2][3] 吞吐量 ----------
        scenarios = [
            ("[1] 纯并发读者", 100, 0, 1000),
            ("[2] 读写混合",   50, 5, 1000),
            ("[3] 写者密集",   5, 50, 1000),
        ]
        for name, r, w, ops in scenarios:
            print(f"\n{name}  ({r} Readers, {w} Writers, {ops} ops/task, 中位数×3)")
            t_rule = await run_throughput(Rule,        r, w, ops)
            t_cond = await run_throughput(CondRWLock, r, w, ops)
            print(f"  你的 Rule (FastTCP): {t_rule:.3f} s")
            print(f"  Condition 读写锁:    {t_cond:.3f} s")
            if t_rule < t_cond:
                print(f"  -> 🏆 快 {t_cond / t_rule:.2f} 倍")
            else:
                print(f"  -> 慢 {t_rule / t_cond:.2f} 倍")

        # ---------- [4] 取消风暴矩阵 ----------
        print("\n" + "=" * 72)
        print("[4] 取消风暴矩阵  (N 读者挂起 → 取消 95%, 中位数×5)")
        print("=" * 72)
        print(f"{'N':>8} | {'shuffle':>7} | {'Rule (ms)':>12} | "
              f"{'Cond (ms)':>12} | {'Cond/Rule':>10} | 判定")
        print("-" * 72)

        for n in (5000, 20000, 50000):
            for shuffle in (False, True):
                t_rule = await run_cancel_storm(Rule,       n, shuffle)
                t_cond = await run_cancel_storm(CondRWLock, n, shuffle)
                ratio = t_cond / t_rule if t_rule > 0 else 0.0
                if ratio > 1.10:
                    tag = "🏆 Rule 明显快"
                elif ratio > 1.02:
                    tag = "✓  Rule 略快"
                elif ratio > 0.98:
                    tag = "≈  打平"
                else:
                    tag = f"❌ Rule 慢 {1/ratio:.2f}x"
                print(
                    f"{n:>8} | {str(shuffle):>7} | "
                    f"{t_rule*1000:>12.2f} | {t_cond*1000:>12.2f} | "
                    f"{ratio:>9.2f}x | {tag}"
                )
        print("=" * 72)

    finally:
        if gc_was_enabled:
            gc.enable()


if __name__ == "__main__":
    asyncio.run(main())