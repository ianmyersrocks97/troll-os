"""Tiny Windows Credential Manager helper (generic credential, current user).

Same ctypes calls as ops/obs_stats_portable.py, with a caller-supplied TARGET. Values are
never printed or logged by this module.
"""
import ctypes
from ctypes import wintypes


class _Cred(ctypes.Structure):
    _fields_ = [('Flags', wintypes.DWORD), ('Type', wintypes.DWORD), ('TargetName', wintypes.LPWSTR),
                ('Comment', wintypes.LPWSTR), ('LastWritten', wintypes.FILETIME),
                ('CredentialBlobSize', wintypes.DWORD), ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)),
                ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD), ('Attributes', ctypes.c_void_p),
                ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR)]


_adv = ctypes.WinDLL('Advapi32.dll', use_last_error=True)
_adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_Cred))]
_adv.CredReadW.restype = wintypes.BOOL
_adv.CredWriteW.argtypes = [ctypes.POINTER(_Cred), wintypes.DWORD]
_adv.CredWriteW.restype = wintypes.BOOL
_adv.CredFree.argtypes = [ctypes.c_void_p]


def read(target):
    ptr = ctypes.POINTER(_Cred)()
    if not _adv.CredReadW(target, 1, 0, ctypes.byref(ptr)):
        code = ctypes.get_last_error()
        if code == 1168:  # ERROR_NOT_FOUND
            return None
        raise ctypes.WinError(code)
    try:
        return ctypes.string_at(ptr.contents.CredentialBlob, ptr.contents.CredentialBlobSize).decode('utf-8')
    finally:
        _adv.CredFree(ptr)


def create(target, value, comment):
    """Create-only: refuses to overwrite an existing credential."""
    if read(target) is not None:
        raise RuntimeError('credential already exists; refusing to overwrite')
    raw = value.encode()
    blob = ctypes.create_string_buffer(raw)
    c = _Cred(Type=1, TargetName=target, Comment=comment, CredentialBlobSize=len(raw),
              CredentialBlob=ctypes.cast(blob, ctypes.POINTER(ctypes.c_ubyte)), Persist=2, UserName='hexGenieOS')
    if not _adv.CredWriteW(ctypes.byref(c), 0):
        raise ctypes.WinError(ctypes.get_last_error())
    if read(target) != value:
        raise RuntimeError('credential round-trip mismatch')
