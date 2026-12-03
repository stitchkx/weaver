"""Current-user Windows DPAPI with provider-specific optional entropy."""
import ctypes
from ctypes import wintypes


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]

    @classmethod
    def from_bytes(cls, value):
        return cls(len(value), ctypes.cast(ctypes.create_string_buffer(value), ctypes.c_void_p))


def transform(value: bytes, binding: bytes, *, decrypt: bool) -> bytes:
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    free = ctypes.WinDLL('kernel32').LocalFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = ctypes.c_void_p
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    ref = ctypes.POINTER(Blob)
    operation.argtypes = [ref, ctypes.c_void_p, ref, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ref]
    operation.restype = wintypes.BOOL
    source, entropy, output = Blob.from_bytes(value), Blob.from_bytes(binding), Blob()
    if not operation(ctypes.byref(source), None, ctypes.byref(entropy), None, None, 1, ctypes.byref(output)):
        raise OSError('Windows 密钥存储不可用。')
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(output.data, 0, output.size)
        free(output.data)
