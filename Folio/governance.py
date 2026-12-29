# SPDX-License-Identifier: AGPL-3.0-or-later
"""Filer policy for managed Windows desktops. It has no effect on other applications."""

import os, json, datetime, getpass, re
from pathlib import Path
from urllib.parse import urlsplit

REGISTRY = r"SOFTWARE\Policies\Folio"


def filename():
    if os.name != "nt":
        return Path("/etc/folio/policy.json")
    import ctypes

    directory = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 35, None, 0, directory) != 0:
        raise ValueError("Windows could not locate the common application data folder.")
    return Path(directory.value) / "Folio" / "policy.json"


def machine():
    if os.name != "nt":
        return None
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            REGISTRY,
            0,
            winreg.KEY_READ | winreg.KEY_WOW64_64KEY,
        ) as key:
            value, kind = winreg.QueryValueEx(key, "Policy")
            if kind != winreg.REG_SZ:
                raise ValueError("Expected a JSON string.")
            return value
    except FileNotFoundError:
        return None


def identity():
    if os.name == "nt":
        import ctypes

        size = ctypes.c_ulong(512)
        name = ctypes.create_unicode_buffer(512)
        if ctypes.windll.secur32.GetUserNameExW(2, name, ctypes.byref(size)):
            return name.value
        raise ValueError("Unable to identify the signed-in Windows account.")
    return getpass.getuser()


def member(sid):
    if not re.fullmatch(r"S-1-\d+(?:-\d+){1,15}", sid):
        raise ValueError("Invalid Windows group SID.")
    if os.name != "nt":
        return False
    import ctypes as C

    adv = C.WinDLL("advapi32", use_last_error=True)
    kernel = C.WinDLL("kernel32", use_last_error=True)
    ptr = C.c_void_p()
    ok = C.c_int()
    adv.ConvertStringSidToSidW.argtypes = [C.c_wchar_p, C.POINTER(C.c_void_p)]
    adv.CheckTokenMembership.argtypes = [C.c_void_p, C.c_void_p, C.POINTER(C.c_int)]
    kernel.LocalFree.argtypes = [C.c_void_p]
    kernel.LocalFree.restype = C.c_void_p
    if not adv.ConvertStringSidToSidW(sid, C.byref(ptr)):
        raise ValueError("Invalid Windows group SID.")
    try:
        if not adv.CheckTokenMembership(None, ptr, C.byref(ok)):
            raise ValueError("Windows could not check account membership.")
        return bool(ok.value)
    finally:
        kernel.LocalFree(ptr)


def validate(s):
    def names(val):
        return isinstance(val, list) and all(
            isinstance(e, str) and e.strip() for e in val
        )

    if not isinstance(s, dict):
        raise ValueError()
    for k in ("accounts", "groupSids", "disabledForRole"):
        mapping = s.get(k, {})
        if not isinstance(mapping, dict):
            raise ValueError()
        for key, value in mapping.items():
            if not key or not (
                names(value)
                if k == "disabledForRole"
                else isinstance(value, str) and value.strip()
            ):
                raise ValueError()
    for k in (
        "allowedParticipants",
        "storageProviders",
        "disabledTools",
        "approvedOutputFolders",
        "allowedDomains",
        "allowedPrinters",
    ):
        if k in s and not names(s[k]):
            raise ValueError()
    if any(not Path(path).is_absolute() for path in s.get("approvedOutputFolders", [])):
        raise ValueError()
    for k in (
        "offline",
        "requireClientCertificates",
        "allowPrivateNetwork",
        "disableRecovery",
    ):
        if k in s and not isinstance(s[k], bool):
            raise ValueError()
    return s


def settings():
    try:
        managed = machine()
        if managed is not None:
            return validate(json.loads(managed))
        try:
            text = filename().read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return {}
        return validate(json.loads(text))
    except Exception as e:
        raise ValueError(
            "Filer cannot read the organization policy. Contact the administrator."
        ) from e


def roles(s, actor):
    allowed = s.get("accounts", {})
    groups = s.get("groupSids", {})
    result = [
        role
        for account, role in allowed.items()
        if account.casefold() == actor.casefold()
    ]
    result.extend(role for sid, role in groups.items() if member(sid))
    if not result and not allowed and not groups:
        result = ["default"]
    return sorted(set(result))


def audit(s, actor, assigned, tool, decision):
    if not s.get("auditFolder"):
        return
    rec = dict(
        time=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        account=actor,
        role=", ".join(assigned),
        tool=tool,
        decision=decision,
    )
    path = Path(s["auditFolder"]) / (datetime.date.today().isoformat() + ".jsonl")
    try:
        with path.open("a", encoding="utf8") as log:
            log.write(json.dumps(rec) + "\n")
    except Exception as e:
        raise ValueError("The configured audit folder is unavailable.") from e


def check(tool, s=None, *, destination=None, address=None, printer=None, provider=None):
    s = settings() if s is None else s
    if not s:
        return
    actor = identity()
    assigned = roles(s, actor)

    def deny(reason):
        audit(s, actor, assigned, tool, "Denied")
        raise ValueError("Organization policy. " + reason)

    if not assigned:
        deny("Your Windows account is not assigned to this workspace.")
    restrictions = set(s.get("disabledTools", []))
    for role in assigned:
        restrictions.update(s.get("disabledForRole", {}).get(role, []))
    if tool in restrictions:
        deny("This tool is disabled for your account.")
    if (
        tool in ("upload", "cloud", "webpage", "team", "phonescan", "api", "network")
        or address
    ):
        if s.get("offline") or "network" in restrictions:
            deny("Network tools are disabled.")
    if provider and provider not in s.get(
        "storageProviders", ["Google Drive", "OneDrive"]
    ):
        deny("Your organization has disabled this storage provider.")
    if address and "allowedDomains" in s:
        url = urlsplit(address)
        host = (url.hostname or "").rstrip(".").lower()
        if (
            url.scheme != "https"
            or not host
            or host not in {n.lower().rstrip(".") for n in s["allowedDomains"]}
        ):
            deny("This destination is not approved.")
    if (
        printer is not None
        and "allowedPrinters" in s
        and printer not in s["allowedPrinters"]
    ):
        deny("This printer is not approved.")
    if destination is not None and "approvedOutputFolders" in s:
        path = Path(destination).resolve()
        if not any(
            path.is_relative_to(Path(p).resolve()) for p in s["approvedOutputFolders"]
        ):
            deny("Choose a folder approved by your organization.")
    audit(s, actor, assigned, tool, "Allowed")


def outbound(key, a):
    s = settings()
    if not s:
        return
    check(key, s, provider=a.get("provider") if key in ("cloud", "upload") else None)
    if a.get("timestamp_url"):
        check("network", s, address=a["timestamp_url"])
    if a.get("online_evidence") or a.get("mode") == "Download language":
        check("network", s)
        if "allowedDomains" in s:
            raise ValueError(
                "Organization policy. Automatic certificate lookup or language downloads require unrestricted provider endpoints."
            )
    if a.get("open_design"):
        check("external", s)
    if key == "batch" and a.get("dest"):
        check("export", s, destination=a["dest"])


def permit(window, tool, **opts):
    try:
        check(tool, **opts)
        return True
    except ValueError as ex:
        if hasattr(window, "notice"):
            window.notice(str(ex))
        else:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.warning(window, "Filer", str(ex))
        return False
