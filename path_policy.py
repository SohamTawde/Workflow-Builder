"""Keep workflows out of protected Windows locations."""

import os
import stat
from pathlib import Path

LOCATION_WARNING = (
    "This location may contain Windows system or program files and we do not recommend it. "
    "Access is blocked. Choose a personal folder such as Documents or Downloads."
)
FILE_WARNING = (
    "System or program files were skipped. Access can affect Windows or installed apps, "
    "and we do not recommend it."
)
PROTECTED_ROOT_NAMES = {
    "$recycle.bin", "boot", "documents and settings", "efi", "perflogs",
    "program files", "program files (x86)", "programdata", "recovery",
    "system volume information", "windows", "windows.old", "windowsapps", "wpsystem",
}
PROTECTED_ENV_PATHS = (
    "SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432",
    "CommonProgramFiles", "CommonProgramFiles(x86)", "CommonProgramW6432",
    "ProgramData", "ALLUSERSPROFILE", "APPDATA", "LOCALAPPDATA",
)
PROTECTED_FILE_NAMES = {"bootmgr", "desktop.ini", "ntldr", "ntuser.dat", "thumbs.db", "usrclass.dat"}
PROGRAM_EXTENSIONS = {
    ".appref-ms", ".appx", ".appxbundle", ".bat", ".cmd", ".com", ".cpl", ".dll",
    ".drv", ".efi", ".exe", ".hta", ".inf", ".jar", ".js", ".jse", ".lnk", ".msi",
    ".msix", ".msixbundle", ".msp", ".ocx", ".ps1", ".psd1", ".psm1", ".py", ".pyw",
    ".reg", ".scr", ".sys", ".url", ".vbe", ".vbs", ".wsf", ".wsh",
}


class ProtectedPathError(ValueError):
    """A workflow tried to use a protected path."""


def has_windows_attribute(info, attribute):
    return bool(getattr(info, "st_file_attributes", 0) & attribute)


def is_protected_file(path, info=None):
    if os.name != "nt":
        return False
    name = path.name.casefold()
    if (
        name.rstrip(". ") != name or name in PROTECTED_FILE_NAMES
        or path.suffix.casefold() in PROGRAM_EXTENSIONS
    ):
        return True
    return info is not None and has_windows_attribute(info, stat.FILE_ATTRIBUTE_SYSTEM)


def check_windows_path(path):
    if len(path.drive) != 2 or not path.drive[0].isalpha() or path.drive[1] != ":":
        raise ProtectedPathError(LOCATION_WARNING)
    parts = path.parts[1:]
    if not parts or parts[0].casefold() in PROTECTED_ROOT_NAMES:
        raise ProtectedPathError(LOCATION_WARNING)
    if any(
        part.casefold() == "appdata" or part.endswith((".", " ")) or ":" in part
        for part in parts
    ):
        raise ProtectedPathError(LOCATION_WARNING)
    for name in PROTECTED_ENV_PATHS:
        value = os.environ.get(name)
        if value and path.is_relative_to(Path(value)):
            raise ProtectedPathError(LOCATION_WARNING)


def resolve_workflow_folder(path):
    if os.name != "nt":
        return path.resolve()

    check_windows_path(path)
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            break
        if has_windows_attribute(info, stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ProtectedPathError(LOCATION_WARNING)
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"Choose a folder. This path is a file: {current}")
        # Resolve each directory before descending so short names or drive aliases
        # cannot hide a protected parent.
        check_windows_path(current.resolve(strict=True))
    resolved = path.resolve()
    check_windows_path(resolved)
    return resolved


def open_regular_file(path):
    """Open the final path component without following a replaced link."""
    if os.name != "nt":
        return path.open("rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK))

    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    # GENERIC_READ, share read/write/delete, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = create(str(path), 0x80000000, 7, None, 3, 0x00200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except OSError:
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle(handle)
        raise
    return os.fdopen(descriptor, "rb")
