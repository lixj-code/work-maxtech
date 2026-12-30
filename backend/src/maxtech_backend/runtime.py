"""进程级运行时装配: 配置、事件总线、任务存储、调度器共享同一份实例。"""

from __future__ import annotations

import asyncio
from typing import Any

from maxtech_backend import config as config_mod
from maxtech_backend import inputs as inputs_mod
from maxtech_backend.config import Config
from maxtech_backend.event_bus import EventBus
from maxtech_backend.runner import Runner
from maxtech_backend.store import RunStore

VERSION = "0.2.0"


class Runtime:
    def __init__(self, config: Config | None = None) -> None:
        self.config = config or config_mod.load_config()
        self.bus = EventBus()
        self.store = RunStore(self.bus)
        self.runner = Runner(self.store, self.config)
        self._loop: asyncio.AbstractEventLoop | None = None

    @property
    def loop(self) -> asyncio.AbstractEventLoop | None:
        return self._loop

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self.bus.bind_loop(loop)
        self.store.bus = self.bus

    def startup(self) -> dict[str, Any]:
        config_mod.ensure_state_dirs()
        loaded = self.store.load()
        interrupted = self.store.mark_interrupted()
        expired = self.store.cleanup_expired()
        cleaned = inputs_mod.cleanup_expired(self.config.upload_expire_hours)
        return {
            "loaded": loaded,
            "interrupted": interrupted,
            "cleaned": cleaned,
            "expired": expired,
        }

    def shutdown(self) -> None:
        self.runner.shutdown()


def build_runtime(config: Config | None = None) -> Runtime:
    return Runtime(config)
