"""Process-local admission and quota control for the single Render worker."""
import hashlib
import math
import os
import re
from collections import OrderedDict, deque
from concurrent.futures import Future
from contextvars import ContextVar
from functools import wraps
from threading import Condition, Lock
from time import monotonic

deadline = ContextVar("deadline", default=None)


class Busy(Exception):
    code = 429

    def __init__(self, seconds, daily=False):
        self.seconds = max(1, math.ceil(seconds))
        self.daily = daily
        super().__init__("AI capacity")


class Gate:
    def __init__(self, rpm=8, parallel=2, window=60):
        self.rpm, self.parallel, self.window = rpm, parallel, window
        self.condition = Condition()
        self.starts = deque()
        self.waiters = deque()
        self.active = 0
        self.blocked_until = 0
        self.daily = False
        self.calls = 0

    def enter(self, end):
        ticket = object()
        with self.condition:
            self.waiters.append(ticket)
            try:
                while True:
                    now = monotonic()
                    while self.starts and self.starts[0]+self.window <= now:
                        self.starts.popleft()
                    delay = max(0, self.blocked_until-now)
                    if self.daily and delay:
                        raise Busy(delay, True)
                    if len(self.starts) >= self.rpm:
                        delay = max(delay, self.starts[0]+self.window-now)
                    if now+delay >= end:
                        raise Busy(delay or 5)
                    if self.waiters[0] is ticket and self.active < self.parallel and not delay:
                        self.active += 1
                        self.calls += 1
                        self.starts.append(now)
                        return
                    self.condition.wait(delay or end-now)
            finally:
                self.waiters.remove(ticket)
                self.condition.notify_all()

    def generate(self, call):
        end = min(monotonic()+70, deadline.get() or float('inf'))
        for attempt in range(2):
            self.enter(end)
            try:
                return call()
            except Exception as exc:
                code = getattr(exc, "code", None)
                if code not in (429, 502, 503, 504):
                    raise
                daily = bool(re.search(r"perday|per.day|daily|limit:\s*0\b", str(exc), re.I))
                match = re.search(r"(?:retry in |retryDelay['\"]?:\s*['\"])(\d+(?:\.\d+)?)s", str(exc), re.I)
                delay = 300 if daily else (float(match[1])+1 if match else 60 if code == 429 else 3)
                with self.condition:
                    if monotonic()+delay > self.blocked_until:
                        self.blocked_until = monotonic()+delay
                        self.daily = daily
                if daily or attempt or monotonic()+delay >= end:
                    raise Busy(delay, daily) from exc
            finally:
                with self.condition:
                    self.active -= 1
                    self.condition.notify_all()


gate = Gate(max(1, int(os.getenv("GEMINI_RPM", "8"))),
            max(1, int(os.getenv("GEMINI_PARALLEL", "2"))))
lock = Lock()
pending = {}
cache = OrderedDict()
stats = {"merged": 0, "hits": 0}


def shared(fn):
    """Coalesce identical requests. Keep only short successful text results in RAM."""
    @wraps(fn)
    def handle(req):
        key = (fn.__name__, hashlib.sha256(req.model_dump_json().encode()).digest())
        with lock:
            now = monotonic()
            while cache and next(iter(cache.values()))[0] <= now:
                cache.popitem(last=False)
            if key in cache:
                stats["hits"] += 1
                return cache[key][1]
            owner = key not in pending
            future = pending.setdefault(key, Future())
            if not owner:
                stats["merged"] += 1
        if not owner:
            return future.result(timeout=275)
        token = deadline.set(now + (175 if fn.__name__ in ("solve", "parse") else 80))
        try:
            result = fn(req)
            if (isinstance(result, dict) and not result.get("error")
                    and not getattr(req, "image", None) and not getattr(req, "images", None)
                    and getattr(req, "subject", None) != "other"
                    and result.get("source") not in ("mock", "math-kernel")
                    and result.get("status") != "uncertain" and len(str(result)) < 64000):
                with lock:
                    cache[key] = (monotonic()+120, result)
                    if len(cache)>64:
                        cache.popitem(last=False)
            future.set_result(result)
            return result
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            deadline.reset(token)
            with lock:
                pending.pop(key, None)
    return handle
