"""PII masking for logs, API responses and the dashboard (feature 47)."""
from __future__ import annotations

import re
from typing import Any

_VPA = re.compile(r"\b([A-Za-z0-9._-]{1,64})@([A-Za-z][A-Za-z0-9.-]{1,32})\b")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[-\s]?)?([6-9]\d{9})(?!\d)")

PII_FIELDS = {"payer_vpa", "payee_vpa", "vpa", "phone", "mobile", "ip_address"}


def mask_vpa(vpa: str | None) -> str | None:
    """user123@oksbi -> us*****@oksbi. Keeps the bank handle (useful, not identifying)."""
    if not vpa:
        return vpa
    if "@" not in vpa:
        return _mask_middle(vpa)
    name, handle = vpa.split("@", 1)
    keep = 2 if len(name) > 3 else 1
    return f"{name[:keep]}{'*' * max(1, len(name) - keep)}@{handle}"


def mask_phone(phone: str | None) -> str | None:
    """9876543210 -> ******3210 (last four digits kept)."""
    if not phone:
        return phone
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 4:
        return "*" * len(digits)
    return "*" * (len(digits) - 4) + digits[-4:]


def mask_ip(ip: str | None) -> str | None:
    if not ip:
        return ip
    parts = ip.split(".")
    return ".".join(parts[:2] + ["x", "x"]) if len(parts) == 4 else _mask_middle(ip)


def _mask_middle(s: str) -> str:
    if len(s) <= 2:
        return "*" * len(s)
    return s[0] + "*" * (len(s) - 2) + s[-1]


def mask_text(text: str) -> str:
    """Mask any VPA or Indian mobile number appearing inside free text (log lines)."""
    text = _VPA.sub(lambda m: mask_vpa(m.group(0)) or "", text)
    return _PHONE.sub(lambda m: mask_phone(m.group(0)) or "", text)


def mask_record(rec: dict[str, Any]) -> dict[str, Any]:
    out = dict(rec)
    for k in PII_FIELDS & out.keys():
        v = out[k]
        if not isinstance(v, str):
            continue
        if k.endswith("vpa"):
            out[k] = mask_vpa(v)
        elif k == "ip_address":
            out[k] = mask_ip(v)
        else:
            out[k] = mask_phone(v)
    return out


def mask_identifier(value: str | None) -> str | None:
    """Device ids and other opaque identifiers: keep the first and last character only."""
    if value is None:
        return None
    return _mask_middle(str(value))
