"""Windows process RSS/private bytes without spawning a shell for every sample."""
import ctypes
from ctypes import wintypes


def process_memory(pid):
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('peak_rss', 'rss', 'peak_paged', 'paged',
                'peak_nonpaged', 'nonpaged', 'commit', 'peak_commit', 'private')]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    handle = kernel.OpenProcess(0x0400 | 0x0010, False, int(pid))
    if not handle:raise ctypes.WinError(ctypes.get_last_error())
    try:
        row = Counters()
        row.cb = ctypes.sizeof(row)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(row), row.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return {'rss_mb':row.rss/1e6, 'peak_rss_mb':row.peak_rss/1e6,
                'private_mb':row.private/1e6, 'peak_private_mb':row.peak_commit/1e6}
    finally:kernel.CloseHandle(handle)
