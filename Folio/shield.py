# SPDX-License-Identifier: AGPL-3.0-or-later
"""Restrictions apply to the disposable renderer only, before parsing the file."""

import os, sys, ctypes as C


def windows_limits():
    from ctypes import wintypes as W

    kernel = C.WinDLL("kernel32", use_last_error=True)
    adv = C.WinDLL("advapi32", use_last_error=True)
    ptr, handle, word = C.c_void_p, W.HANDLE, W.DWORD

    class Basic(C.Structure):
        _fields_ = [
            ("process_time", C.c_int64),
            ("job_time", C.c_int64),
            ("flags", word),
            ("minimum", C.c_size_t),
            ("maximum", C.c_size_t),
            ("active", word),
            ("affinity", C.c_size_t),
            ("priority", word),
            ("scheduling", word),
        ]

    class Extended(C.Structure):
        _fields_ = [
            ("limits", Basic),
            ("io", C.c_uint64 * 6),
            ("process_memory", C.c_size_t),
            ("job_memory", C.c_size_t),
            ("peak_process", C.c_size_t),
            ("peak_job", C.c_size_t),
        ]

    class Label(C.Structure):
        _fields_ = [("sid", ptr), ("attributes", word)]

    def fn(lib, name, out, *args):
        f = getattr(lib, name)
        f.argtypes = args
        f.restype = out
        return f

    def checked(result):
        if not result:
            raise C.WinError(C.get_last_error())
        return result

    process = fn(kernel, "GetCurrentProcess", handle)()
    job = checked(fn(kernel, "CreateJobObjectW", handle, ptr, W.LPCWSTR)(None, None))
    # This non-inheritable handle is intentionally retained until the worker exits.
    limit = Extended()
    limit.limits.flags = 0x00000008 | 0x00000100 | 0x00002000
    limit.limits.active = 1
    limit.process_memory = 1536 * 1024**2
    configure = fn(kernel, "SetInformationJobObject", W.BOOL, handle, word, ptr, word)
    checked(configure(job, 9, C.byref(limit), C.sizeof(limit)))
    ui = word(0xFF)
    checked(configure(job, 4, C.byref(ui), C.sizeof(ui)))
    checked(
        fn(kernel, "AssignProcessToJobObject", W.BOOL, handle, handle)(job, process)
    )
    token = handle()
    checked(
        fn(adv, "OpenProcessToken", W.BOOL, handle, word, ptr)(
            process, 0x80 | 0x08, C.byref(token)
        )
    )
    sid = ptr()
    try:
        checked(
            fn(adv, "ConvertStringSidToSidW", W.BOOL, W.LPCWSTR, ptr)(
                "S-1-16-4096", C.byref(sid)
            )
        )
        label = Label(sid, 0x20)
        length = fn(adv, "GetLengthSid", word, ptr)(sid)
        checked(
            fn(adv, "SetTokenInformation", W.BOOL, handle, word, ptr, word)(
                token, 25, C.byref(label), C.sizeof(label) + length
            )
        )
    finally:
        if sid:
            fn(kernel, "LocalFree", ptr, ptr)(sid)
        fn(kernel, "CloseHandle", W.BOOL, handle)(token)


def enter():
    if os.name == "nt":
        try:
            windows_limits()
        except Exception as ex:
            raise ValueError(
                "Windows could not restrict this renderer. The file has not been opened."
            ) from ex
        return "Windows low integrity"
    if sys.platform.startswith("linux"):
        import resource

        if C.CDLL(None).prctl(38, 1, 0, 0, 0) != 0:
            raise ValueError("Unable to limit the renderer.")
        for k, n in [
            (resource.RLIMIT_CPU, 180),
            (resource.RLIMIT_CORE, 0),
            (resource.RLIMIT_FSIZE, 0),
        ]:
            cap = resource.getrlimit(k)[1]
            n = n if cap == resource.RLIM_INFINITY else min(n, cap)
            resource.setrlimit(k, (n, n))
        return "Linux worker limits"
    raise ValueError("The restricted worker requires Windows or Linux.")
