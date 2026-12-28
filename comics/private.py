"""Windows per-user DPAPI. No plaintext key file or command line argument."""

import ctypes as ct
from ctypes import wintypes as wt
import os


class Blob(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]


def convert(raw, method):
    src = Blob(len(raw), ct.cast(ct.c_char_p(raw), ct.c_void_p))
    out = Blob()
    if not getattr(ct.windll.crypt32, method)(ct.byref(src), None, None, None, None, 1, ct.byref(out)):
        raise OSError("DPAPI unavailable")
    try:
        return ct.string_at(out.data, out.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(out.data))


def store_key(home, key):
    if os.name != "nt" or not key or len(key) > 4096 or not key.isascii() or not key.isprintable():
        raise ValueError("use GEYI_COMIC_N_KEY")
    path = home / "n.private"
    tmp = home / "n.private.part"
    tmp.write_bytes(convert(key.encode(), "CryptProtectData"))
    tmp.replace(path)


def decrypt(data):
    return convert(data, "CryptUnprotectData").decode()
