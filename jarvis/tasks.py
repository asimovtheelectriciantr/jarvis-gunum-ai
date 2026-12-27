"""Uzun işlemler için görev yöneticisi: ilerleme, iptal ve sonuç doğrulama.

Bir görev ancak `verify` fonksiyonu sonucu onaylarsa "tamamlandı" sayılır.
İşlemin hatasız bitmesi tek başına başarı değildir.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from .events import EventBus

STATES = ("running", "succeeded", "unverified", "failed", "cancelled")


class TaskContext:
    def __init__(self, task: "Task", bus: EventBus):
        self._task, self._bus = task, bus

    def progress(self, fraction: float, note: str = "") -> None:
        self._task.progress = max(0.0, min(1.0, fraction))
        self._task.note = note
        self._bus.publish("task_update", self._task.public(), source="tasks")

    @property
    def cancelled(self) -> bool:
        return self._task.cancel_event.is_set()


@dataclass
class Task:
    id: str
    name: str
    state: str = "running"
    progress: float = 0.0
    note: str = ""
    result: Any = None
    error: str = ""
    started: float = field(default_factory=time.time)
    finished: float | None = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    handle: asyncio.Task | None = None

    def public(self) -> dict:
        return {"id": self.id, "name": self.name, "state": self.state,
                "progress": round(self.progress, 3), "note": self.note,
                "error": self.error, "started": self.started, "finished": self.finished}


Runner = Callable[[TaskContext], Awaitable[Any]]
Verifier = Callable[[Any], tuple[bool, str]]


class TaskManager:
    def __init__(self, bus: EventBus):
        self.bus = bus
        self.tasks: dict[str, Task] = {}

    def start(self, name: str, runner: Runner, verify: Verifier | None = None) -> Task:
        t = Task(uuid.uuid4().hex[:10], name)
        self.tasks[t.id] = t
        t.handle = asyncio.create_task(self._run(t, runner, verify))
        self.bus.publish("task_update", t.public(), source="tasks", feed=True)
        return t

    async def _run(self, t: Task, runner: Runner, verify: Verifier | None) -> None:
        ctx = TaskContext(t, self.bus)
        try:
            t.result = await runner(ctx)
            if verify is None:
                t.state = "unverified"
                t.note = "Sonuç otomatik doğrulanamadı"
            else:
                ok, why = verify(t.result)
                t.state = "succeeded" if ok else "failed"
                t.note = why
                t.progress = 1.0 if ok else t.progress
        except asyncio.CancelledError:
            t.state, t.note = "cancelled", "Kullanıcı iptal etti"
        except Exception as e:  # görev hatası sistemi düşürmesin
            t.state, t.error = "failed", f"{type(e).__name__}: {e}"
        finally:
            t.finished = time.time()
            self.bus.publish("task_update", t.public(), source="tasks", feed=True)

    def cancel(self, task_id: str) -> bool:
        t = self.tasks.get(task_id)
        if not t or t.state != "running":
            return False
        t.cancel_event.set()
        if t.handle:
            t.handle.cancel()
        return True

    def cancel_all(self) -> int:
        return sum(self.cancel(tid) for tid in list(self.tasks))

    async def wait(self, task_id: str) -> Task:
        t = self.tasks[task_id]
        if t.handle:
            try:
                await t.handle
            except asyncio.CancelledError:
                pass
        return t

    def list(self) -> list[dict]:
        return [t.public() for t in sorted(self.tasks.values(), key=lambda x: -x.started)[:30]]
