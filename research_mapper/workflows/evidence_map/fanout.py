"""Glue for driving dspy fan-outs from a step."""

import contextvars
import logging
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Any

import dspy

from research_mapper.engine.context import StepContext

logger = logging.getLogger(__name__)

NO_STRAGGLER_RESUBMISSION = 0

MAX_CONCURRENCY = 16


class ProgressTracker:
    """Reports fan-out progress back to the operation."""

    def __init__(self, ctx: StepContext, total: int, note: str, done: int = 0):
        self._ctx = ctx
        self._total = total
        self._note = note
        self._done = done
        self._failed = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        self._ctx.progress(self._done, self._total, note=self._note)

    def fan_out(
        self,
        module: dspy.Module,
        examples: list[dspy.Example],
        num_threads: int | None = None,
    ) -> list[Any]:
        return _Tracked(module, self).batch(
            examples,
            num_threads=num_threads or MAX_CONCURRENCY,
            max_errors=len(examples) + 1,
            timeout=NO_STRAGGLER_RESUBMISSION,
        )

    def stream[T](
        self,
        module: dspy.Module,
        items: Iterable[T],
        example_of: Callable[[T], dspy.Example],
        write: Callable[[list[tuple[T, Any]]], None],
        num_threads: int | None = None,
        write_every: int | None = None,
    ) -> None:
        """
        Run `module` over `items` with every thread kept busy, writing as results come.

        Unlike fanning out a group at a time, a slow call holds up only its own thread:
        the next item starts as soon as any call finishes. `items` is read lazily, so
        a generator that looks references up a page at a time is read while the last
        calls of the page before are still running. `write` is called on this thread
        with (item, prediction) pairs, the prediction None where the call failed,
        every `write_every` results (num_threads by default) and once at the end.
        """
        threads = num_threads or MAX_CONCURRENCY
        write_every = write_every or threads
        source = iter(items)
        running: dict[Future, T] = {}
        finished: list[tuple[T, Any]] = []
        exhausted = False
        with ThreadPoolExecutor(max_workers=threads) as pool:
            try:
                while True:
                    while not exhausted and len(running) < threads:
                        try:
                            item = next(source)
                        except StopIteration:
                            exhausted = True
                            break
                        # Each call runs in a copy of this thread's context, so dspy
                        # settings scoped with dspy.context reach it, as dspy's own
                        # Parallel arranges.
                        call = contextvars.copy_context().run
                        future = pool.submit(call, self._call, module, example_of(item))
                        running[future] = item
                    if not running:
                        break
                    done, _ = wait(running, return_when=FIRST_COMPLETED)
                    finished.extend(
                        (running.pop(future), future.result()) for future in done
                    )
                    if len(finished) >= write_every:
                        batch, finished = finished, []
                        write(batch)
            except Exception:
                # The source failed (a lookup, say): keep what was paid for. The
                # calls already running finish, and everything finished is written
                # before the error goes on, so a retry doesn't pay for it again.
                done, _ = wait(running)
                finished.extend(
                    (running.pop(future), future.result()) for future in done
                )
                if finished:
                    write(finished)
                raise
        if finished:
            write(finished)

    def _call(self, module: dspy.Module, example: dspy.Example) -> Any:
        """One call, counted; a failure is logged and comes back as None."""
        try:
            prediction = module(**example.inputs())
        except Exception:
            logger.exception("a call failed in %s", self._note)
            self.report(failed=True)
            return None
        self.report(failed=False)
        return prediction

    @property
    def failed(self) -> int:
        with self._lock:
            return self._failed

    def report(self, failed: bool) -> None:
        with self._lock:
            self._done += 1
            if failed:
                self._failed += 1
            done, failures = self._done, self._failed
        self._ctx.progress(done, self._total, failed=failures, note=self._note)


class _Tracked(dspy.Module):
    def __init__(self, inner: dspy.Module, tracker: ProgressTracker):
        self._inner = inner
        self._tracker = tracker

    def forward(self, **inputs: Any) -> dspy.Prediction:
        try:
            prediction = self._inner(**inputs)
        except Exception:
            self._tracker.report(failed=True)
            raise
        self._tracker.report(failed=False)
        return prediction
