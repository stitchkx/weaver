"""Packaged local web assets."""
from importlib.resources import files


def asset(name: str) -> bytes:
    return files(__name__).joinpath(name).read_bytes()
