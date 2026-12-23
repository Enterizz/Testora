from datetime import datetime


def license_type_label(value):
    return {
        "lifetime": "Vĩnh viễn",
        "subscription": "Có thời hạn",
    }.get(str(value or "").strip().lower(), "Bản quyền")


def get_license_role_label(claims):
    return "Bản quyền"


def license_summary(claims):
    kind = str(claims.get("license_type", "")).strip().lower()
    label = license_type_label(kind)
    expiry = claims.get("expires_at")
    if expiry is None:
        return label
    try:
        date = datetime.fromtimestamp(int(expiry)).strftime("%d/%m/%Y")
        return f"{label} · Hết hạn {date}"
    except (TypeError, ValueError, OSError, OverflowError):
        return label
