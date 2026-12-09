"""Per-application registry of active outbound model HTTP connections for cooperative shutdown."""
from contextlib import contextmanager
import os
import socket
import threading


class ShutdownAborted(OSError):
    """Raised when an outbound model HTTP connection is rejected or aborted during shutdown."""


class ActiveConnections:
    def __init__(self):
        self._lock = threading.Lock()
        self._connections = set()
        self._aborted = False

    @property
    def aborted(self) -> bool:
        with self._lock:
            return self._aborted

    @staticmethod
    def _close_one(conn) -> None:
        sock = getattr(conn, 'sock', None)
        if sock is None:
            resp = getattr(conn, '_response', None)
            sock = getattr(getattr(getattr(resp, 'fp', None), 'raw', None), '_sock', None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            if os.name == 'nt' and isinstance(sock, socket.socket):
                # Winsock recv() does not wake on shutdown() while HTTPResponse.fp holds _io_refs > 0.
                # _real_close is a CPython private API; Windows 3.10/3.13 CI runs test_shutdown_exit to guard it.
                real_close = getattr(socket.socket, '_real_close', None)
                try:
                    if real_close is not None:
                        real_close(sock)
                    else:
                        sock.close()
                except OSError:
                    pass
        try:
            conn.close()
        except OSError:
            pass

    @contextmanager
    def track(self, conn):
        """Register an http.client connection before connect(); reject if already aborted."""
        with self._lock:
            if self._aborted:
                self._close_one(conn)
                raise ShutdownAborted('Application is shutting down')
            self._connections.add(conn)
        orig_connect = conn.connect

        def guarded_connect():
            if self.aborted:
                raise ShutdownAborted('Application is shutting down')
            orig_connect()
            if self.aborted:
                self._close_one(conn)
                raise ShutdownAborted('Application is shutting down')

        conn.connect = guarded_connect
        try:
            yield conn
        finally:
            with self._lock:
                self._connections.discard(conn)

    def abort_all(self) -> int:
        """Reject future connections and cooperatively wake blocked sockets without killing threads."""
        with self._lock:
            self._aborted = True
            active = tuple(self._connections)
        for conn in active:
            self._close_one(conn)
        return len(active)
