"""Owned-process IO tests: a deadline is assertion FAILURE, never a typed refusal."""

import functools
import multiprocessing
import queue
import threading
import time
import traceback

_channel = None


def consumer_ready(identity):
    if _channel is not None:
        _channel.send(("ready", identity))


def bounded_call(action, *, timeout=12):
    context = multiprocessing.get_context("fork")
    parent, child = context.Pipe()

    def run():
        global _channel
        parent.close()
        _channel = child
        try:
            action()
            child.send(("done", None))
        except BaseException:
            child.send(("failure", traceback.format_exc()))
        finally:
            child.close()

    process = context.Process(target=run)
    process.start()
    child.close()
    ready = []
    deadline = time.monotonic() + timeout
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not parent.poll(remaining):
                raise AssertionError(f"IO child deadline exceeded; consumer readiness={ready!r}")
            received: queue.Queue[tuple[str, object] | BaseException] = queue.Queue(maxsize=1)

            def receive(received=received) -> None:
                try:
                    received.put(parent.recv())
                except BaseException as exc:
                    received.put(exc)

            thread = threading.Thread(target=receive, daemon=True)
            thread.start()
            thread.join(max(0, deadline - time.monotonic()))
            if thread.is_alive():
                raise AssertionError(f"IO child deadline exceeded; consumer readiness={ready!r}")
            message = received.get_nowait()
            if isinstance(message, BaseException):
                if isinstance(message, EOFError):
                    raise AssertionError(
                        "IO child exited without a completed assertion"
                    ) from message
                raise message
            kind, payload = message
            if kind == "ready":
                ready.append(payload)
            elif kind == "failure":
                raise AssertionError(payload)
            else:
                process.join(max(0, deadline - time.monotonic()))
                assert not process.is_alive(), "IO child did not exit after its assertions"
                assert process.exitcode == 0, "IO child failed"
                return
    finally:
        if process.is_alive():
            process.terminate()
            process.join(1)
        if process.is_alive():
            process.kill()
            process.join(2)
        parent.close()
        assert not process.is_alive(), "Owned IO child could not be reaped"


def bounded_io_test(function):
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        bounded_call(lambda: function(*args, **kwargs))

    return wrapped
