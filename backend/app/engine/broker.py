"""执行事件总线：把内核产出的事件实时广播给所有订阅者（SSE），并保留历史便于回看。

用内存队列而不是数据库表，是刻意的取舍：
  - DuckDB 只有单写者，每来一条日志就写库会把整个批次卡死；
  - 日志属于“过程数据”，回放需求用文件（run_*.log）就够，不必进库。
"""
from __future__ import annotations

import threading
from collections import defaultdict, deque
from queue import Empty, Queue
from typing import Iterator

_MAX_HISTORY = 8000
_SENTINEL = {"ev": "__end__"}


class RunBroker:
    _instance: "RunBroker | None" = None

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: dict[int, list[Queue]] = defaultdict(list)
        self._history: dict[int, deque] = defaultdict(lambda: deque(maxlen=_MAX_HISTORY))
        self._closed: set[int] = set()

    @classmethod
    def instance(cls) -> "RunBroker":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def publish(self, run_id: int, event: dict) -> None:
        with self._lock:
            self._history[run_id].append(event)
            subscribers = list(self._subs.get(run_id, []))
        for q in subscribers:
            q.put(event)

    def subscribe(self, run_id: int, replay: bool = True) -> Queue:
        q: Queue = Queue()
        with self._lock:
            self._subs[run_id].append(q)
            history = list(self._history.get(run_id, [])) if replay else []
        for ev in history:
            q.put(ev)
        return q

    def unsubscribe(self, run_id: int, q: Queue) -> None:
        with self._lock:
            if q in self._subs.get(run_id, []):
                self._subs[run_id].remove(q)

    def close(self, run_id: int) -> None:
        with self._lock:
            self._closed.add(run_id)
            subscribers = list(self._subs.get(run_id, []))
            self._subs.pop(run_id, None)
        for q in subscribers:
            q.put(_SENTINEL)

    def stream(self, run_id: int, idle_timeout: float = 30.0) -> Iterator[dict | None]:
        """供 SSE 使用的生成器：有事件就吐，长时间没事件吐心跳(None)。"""
        # 批次已经结束：把历史事件放完就收尾，避免前端连接永远挂着
        if run_id in self._closed:
            for ev in list(self._history.get(run_id, [])):
                yield ev
            return

        q = self.subscribe(run_id)
        try:
            while True:
                try:
                    ev = q.get(timeout=idle_timeout)
                except Empty:
                    # 期间批次可能已经结束
                    if run_id in self._closed:
                        return
                    yield None
                    continue
                if ev is _SENTINEL:
                    return
                yield ev
        finally:
            self.unsubscribe(run_id, q)


broker = RunBroker.instance()
