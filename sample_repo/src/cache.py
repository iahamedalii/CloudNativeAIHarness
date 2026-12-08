"""In-memory LRU Cache implementation."""

from collections import OrderedDict
from typing import Any


class LRUCache:
    def __init__(self, capacity: int):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._store: OrderedDict[str, Any] = OrderedDict()

    def get(self, key: str) -> Any:
        if key not in self._store:
            return None
        # BUG: does not mark accessed key as most recently used
        return self._store[key]

    def put(self, key: str, value: Any) -> None:
        if key in self._store:
            self._store[key] = value
            self._store.move_to_end(key)
            return
        if len(self._store) >= self.capacity:
            # BUG: pops most recently used (last=True) instead of least recently used (last=False)
            self._store.popitem(last=True)
        self._store[key] = value
