"""Bound Webmin connections, including DNS, TLS and slowly arriving replies."""
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

_dialers = ThreadPoolExecutor(16)
_slots = threading.BoundedSemaphore(16)
_lock = threading.Lock()
_active = {}


class Busy(Exception):
    """Local capacity exhausted. This does not mean the server is offline."""


def release(address):
    with _lock:
        _active[address] -= 1
        if not _active[address]:
            del _active[address]


@contextmanager
def connected(conn, address, timeout):
    address = address.lower()
    deadline = time.monotonic() + timeout
    with _lock:
        if _active.get(address, 0) >= 2:
            raise Busy()
        _active[address] = _active.get(address, 0) + 1

    def discard(future):
        try:
            conn.close()
        finally:
            release(address)

    timer = None
    abandoned = False
    try:
        # The system resolver can outlive socket timeouts. Keep a late dial
        # charged to this host until it finishes. It never sends credentials.
        conn.timeout = min(timeout, 6)
        if not _slots.acquire(blocking=False):
            raise Busy()
        try:
            dial = _dialers.submit(conn.connect)
        except Exception:
            _slots.release()
            raise
        dial.add_done_callback(lambda _: _slots.release())
        try:
            dial.result(timeout=max(0, min(6, deadline-time.monotonic())))
        except TimeoutError:
            abandoned = True
            dial.add_done_callback(discard)
            raise

        sock = conn.sock
        def interrupt():
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

        remaining = deadline-time.monotonic()
        if remaining <= 0:
            raise TimeoutError()
        sock.settimeout(remaining)
        timer = threading.Timer(remaining, interrupt)
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            if time.monotonic() >= deadline:
                raise TimeoutError('Webmin request deadline exceeded')
    finally:
        if timer:
            timer.cancel()
        if not abandoned:
            discard(None)
