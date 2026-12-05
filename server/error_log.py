"""Bounded local diagnostics without request or exception text."""
import logging
from logging.handlers import RotatingFileHandler
from threading import Lock


class ErrorLog:
    def __init__(self, directory):
        self.path = directory / 'errors.log'
        self.lock = Lock()

    def __call__(self, location, error):
        # Never use str(error), exc_info, request data or provider output.
        record = logging.LogRecord('weaver', logging.ERROR, '', 0,
                                   '%s: %s', (location, type(error).__name__), None)
        with self.lock:
            try:
                handler = RotatingFileHandler(self.path, maxBytes=128 * 1024, backupCount=2, encoding='utf-8')
                try:
                    handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
                    handler.handle(record)
                finally:
                    handler.close()
            except OSError:
                pass  # Recording an error must not change the API result.
