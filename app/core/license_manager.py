




from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PRODUCT_ID = "Testora"
SCHEMA_VERSION = 1
CLOCK_SKEW_SECONDS = 300
PUBLIC_KEY_PATH = Path(__file__).resolve().parents[1] / "assets" / "license_public_key.pem"
PUBLIC_KEYS_DIR = PUBLIC_KEY_PATH.parent / "license_public_keys"
KEYRING_SERVICE = "Testora.Licensing.v1"
CERT_ACCOUNT = "activation-certificate"
DEVICE_ACCOUNT = "installation-id"
CLOCK_ACCOUNT = "last-validated-time"
SERVER_ACCOUNT = "license-server-url"
_REQUIRED = {"schema_version", "license_id", "product_id", "license_type", "device_binding",
             "issued_at", "expires_at", "activation_id", "permissions", "signature_key_id"}


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def data_dir() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA") or Path.home()) / PRODUCT_ID
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support" / PRODUCT_ID
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / PRODUCT_ID.lower()
    root.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o700)
    except OSError:
        pass
    return root


def _keyring_get(account: str) -> Optional[str]:
    try:
        import keyring
        value = keyring.get_password(KEYRING_SERVICE, account)
        return value if value else None
    except Exception:
        return None


def _keyring_set(account: str, value: str) -> bool:
    try:
        import keyring
        keyring.set_password(KEYRING_SERVICE, account, value)
        return True
    except Exception:
        return False


def _fallback_path(account: str) -> Path:
    names = {DEVICE_ACCOUNT: "device.json", CERT_ACCOUNT: "activation.json",
             CLOCK_ACCOUNT: "clock.json", SERVER_ACCOUNT: "server.json"}
    return data_dir() / names.get(account, "activation.json")


def _read_secret(account: str) -> Optional[str]:
    value = _keyring_get(account)
    if value:
        return value
    try:
        payload = json.loads(_fallback_path(account).read_text(encoding="utf-8"))
        return payload.get("value") if isinstance(payload, dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def _write_secret(account: str, value: str) -> None:
    if _keyring_set(account, value):
        return
    path = _fallback_path(account)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps({"value": value}, separators=(",", ":")), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def device_id() -> str:

    value = _read_secret(DEVICE_ACCOUNT)
    if value:
        try:
            return str(uuid.UUID(value)).upper()
        except ValueError:
            pass
    value = str(uuid.UUID(bytes=secrets.token_bytes(16), version=4)).upper()
    _write_secret(DEVICE_ACCOUNT, value)
    return value


def _load_public_key(key_id: str = "ed25519-1") -> Ed25519PublicKey:
    if not key_id.startswith("ed25519-") or not key_id.removeprefix("ed25519-").isdigit():
        raise ValueError("Unknown signing key id")
    key_path = PUBLIC_KEYS_DIR / f"{key_id}.pem"
    if not key_path.exists() and key_id == "ed25519-1":
        key_path = PUBLIC_KEY_PATH
    raw = key_path.read_bytes()
    key = serialization.load_pem_public_key(raw)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Embedded public key is not Ed25519")
    return key


def verify_certificate(certificate: Any, *, public_key: Optional[Ed25519PublicKey] = None,
                       expected_device: Optional[str] = None, now: Optional[int] = None) -> Dict[str, Any]:

    if isinstance(certificate, str):
        try:
            certificate = json.loads(certificate)
        except json.JSONDecodeError as exc:
            raise ValueError("Certificate is not valid JSON") from exc
    if not isinstance(certificate, dict) or set(certificate) != {"claims", "signature"}:
        raise ValueError("Certificate must contain claims and signature")
    claims = certificate["claims"]
    if not isinstance(claims, dict) or not _REQUIRED.issubset(claims):
        raise ValueError("Certificate is missing required fields")
    if claims["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported certificate schema")
    if claims["product_id"] != PRODUCT_ID:
        raise ValueError("Certificate is for a different product")
    if claims["license_type"] not in ("lifetime", "subscription"):
        raise ValueError("Invalid license type")
    if not isinstance(claims["permissions"], list):
        raise ValueError("Invalid permissions")
    if not isinstance(certificate["signature"], str):
        raise ValueError("Invalid certificate signature")
    try:
        (public_key or _load_public_key(claims["signature_key_id"])).verify(
            _unb64(certificate["signature"]), canonical_json(claims))
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("Certificate signature is invalid") from exc
    if expected_device is not None and claims["device_binding"] != expected_device:
        raise ValueError("Certificate belongs to a different installation")
    current = int(time.time()) if now is None else int(now)
    issued = int(claims["issued_at"])
    if issued > current + 300:
        raise ValueError("Certificate is not active yet")
    expiry = claims["expires_at"]
    if claims["license_type"] == "lifetime":
        if expiry is not None:
            raise ValueError("Lifetime certificate must not expire")
    else:
        if expiry is None:
            raise ValueError("Subscription certificate must have an expiry")
        expiry = int(expiry)
        grace_until = int(claims.get("grace_until", expiry))
        if current >= grace_until:
            raise ValueError("Subscription has expired")
    return claims


def _load_certificate() -> Optional[dict]:
    raw = _read_secret(CERT_ACCOUNT)
    if raw:
        try:
            value = json.loads(raw)
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None
    try:
        return json.loads(_fallback_path(CERT_ACCOUNT).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def install_certificate(certificate: Any) -> Dict[str, Any]:
    if isinstance(certificate, str):
        try:
            certificate = json.loads(certificate)
        except json.JSONDecodeError as exc:
            raise ValueError("Certificate is not valid JSON") from exc
    claims = verify_certificate(certificate, expected_device=device_id())
    _write_secret(CERT_ACCOUNT, canonical_json(certificate).decode("utf-8"))
    _write_secret(CLOCK_ACCOUNT, str(int(time.time())))
    return claims


def create_offline_activation_request(license_key: str) -> Dict[str, Any]:

    key = license_key.strip()
    if not key:
        raise ValueError("License key is required")
    try:
        digest = hashlib.sha256(key.upper().encode("ascii", "strict")).hexdigest()
    except UnicodeEncodeError as exc:
        raise ValueError("License key must contain ASCII characters only") from exc
    return {"schema_version": 1, "request_id": str(uuid.uuid4()),
            "product_id": PRODUCT_ID, "device_id": device_id(),
            "license_key_hash": digest, "requested_at": int(time.time())}


def export_offline_activation_request(path: Any, license_key: str) -> Dict[str, Any]:
    request = create_offline_activation_request(license_key)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return request


def import_offline_certificate(path: Any) -> Dict[str, Any]:
    try:
        certificate = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Cannot read a valid license certificate file") from exc
    return install_certificate(certificate)


def clear_activation() -> None:
    try:
        import keyring
        keyring.delete_password(KEYRING_SERVICE, CERT_ACCOUNT)
    except Exception:
        pass
    for name in (CERT_ACCOUNT, CLOCK_ACCOUNT):
        try:
            _fallback_path(name).unlink(missing_ok=True)
        except OSError:
            pass


def license_status() -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    certificate = _load_certificate()
    if certificate is None:
        return False, "No activation installed", None
    try:
        now = int(time.time())
        previous = _read_secret(CLOCK_ACCOUNT)
        if not previous:
            return False, "Local validation record is missing; connect online to verify the license", None
        if now + CLOCK_SKEW_SECONDS < int(previous):
            return False, "System clock moved backwards; connect online or contact support", None
        claims = verify_certificate(certificate, expected_device=device_id())
        _write_secret(CLOCK_ACCOUNT, str(max(now, int(previous or 0))))
        return True, "Licensed", claims
    except (ValueError, TypeError, KeyError, InvalidSignature) as exc:
        return False, str(exc), None


def get_license_role() -> str:
    """Trả về vai trò của bản quyền hiện tại.
    Tất cả các key hợp lệ đều được cấp toàn quyền sử dụng các tính năng của Testora.
    """
    active, _, claims = license_status()
    if not active or not claims:
        return "none"
    return "teacher"


def has_permission(perm: str) -> bool:
    """Kiểm tra quyền truy cập tính năng (toàn quyền cho key đã kích hoạt)."""
    active, _, claims = license_status()
    return active and bool(claims)


def _normalize_server_url(server_url: str) -> str:
    if not isinstance(server_url, str) or not server_url.strip() or len(server_url) > 2048:
        raise ValueError("A valid license server URL is required")
    value = server_url.strip()
    if any(ord(character) < 32 for character in value):
        raise ValueError("License server URL contains invalid characters")
    try:
        parsed = urlsplit(value)
        parsed.port
    except ValueError as exc:
        raise ValueError("License server URL is invalid") from exc
    hostname = parsed.hostname
    local_http = parsed.scheme.lower() == "http" and hostname in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme.lower() != "https" and not local_http:
        raise ValueError("Remote license servers must use HTTPS")
    if not hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("License server URL must not contain credentials")
    if parsed.query or parsed.fragment:
        raise ValueError("License server URL must not contain a query or fragment")
    path = parsed.path.rstrip("/")
    return urlunsplit((parsed.scheme.lower(), parsed.netloc, path, "", "")).rstrip("/")


def _license_endpoint(server_url: str, endpoint: str) -> Tuple[str, str]:
    if endpoint not in {"activate", "validate", "refresh"}:
        raise ValueError("Unknown license API endpoint")
    normalized = _normalize_server_url(server_url)
    return normalized, f"{normalized}/api/v1/{endpoint}"


def activate_online(server_url: str, license_key: str, *, timeout: float = 10.0) -> Dict[str, Any]:
    normalized_url, endpoint_url = _license_endpoint(server_url, "activate")
    import httpx
    response = httpx.post(endpoint_url,
                          json={"license_key": license_key.strip(), "device_id": device_id(),
                                "product_id": PRODUCT_ID},
                          headers={"User-Agent": "TestoraClient/1.0", "Accept": "application/json"},
                          timeout=timeout)
    response.raise_for_status()
    claims = install_certificate(response.json()["certificate"])
    _write_secret(SERVER_ACCOUNT, normalized_url)
    return claims


def configured_server_url() -> str:
    saved = _read_secret(SERVER_ACCOUNT)
    if saved:
        return saved
    configured = os.environ.get("TESTORA_LICENSE_SERVER_URL", "")
    if configured:
        return configured
    config_path = PUBLIC_KEY_PATH.parent / "license_config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        return str(config.get("license_server_url", "")).strip()
    except (OSError, ValueError, AttributeError):
        return ""


def refresh_online(server_url: str, *, timeout: float = 10.0) -> Dict[str, Any]:
    certificate = _load_certificate()
    if not certificate:
        raise ValueError("No activation installed")
    _normalized_url, endpoint_url = _license_endpoint(server_url, "refresh")
    import httpx
    response = httpx.post(endpoint_url,
                          json={"certificate": certificate, "device_id": device_id()},
                          headers={"User-Agent": "TestoraClient/1.0", "Accept": "application/json"},
                          timeout=timeout)
    response.raise_for_status()
    result = response.json()
    if result.get("certificate"):
        return install_certificate(result["certificate"])
    if result.get("status") == "revoked":
        raise ValueError("License has been revoked")
    return verify_certificate(certificate, expected_device=device_id())


def validate_online_status(timeout: float = 5.0) -> Tuple[Optional[bool], str]:







    active, reason, certificate_claims = license_status()
    if not active or not certificate_claims:
        return False, reason or "No valid activation installed"

    server_url = _read_secret(SERVER_ACCOUNT) or configured_server_url()
    if not server_url:
        return None, "No online license server configured"
    try:
        _normalized_url, endpoint_url = _license_endpoint(server_url, "validate")
    except ValueError as exc:
        return None, str(exc)

    certificate = _load_certificate()
    if not certificate:
        return False, "No activation installed"

    import httpx
    try:
        response = httpx.post(endpoint_url,
                              json={"certificate": certificate, "device_id": device_id()},
                              headers={"User-Agent": "TestoraClient/1.0", "Accept": "application/json"},
                              timeout=timeout)
    except httpx.RequestError as exc:
        return None, str(exc)

    try:
        payload = response.json()
    except ValueError:
        payload = {}
    if response.status_code == 200 and payload.get("status") == "active":
        return True, "License active"

    if response.status_code in (400, 401, 403) and \
            response.headers.get("content-type", "").lower().startswith("application/json"):
        detail = str(payload.get("detail", ""))
        lowered = detail.lower()
        terminal_reasons = ("license", "activation", "certificate", "signature",
                            "device mismatch", "wrong product")
        if any(term in lowered for term in terminal_reasons):
            clear_activation()
            return False, detail or "License is no longer active"

    return None, f"License server returned HTTP {response.status_code}"


def synchronize_online_status(timeout: float = 3.0) -> Tuple[bool, str]:

    server_url = _read_secret(SERVER_ACCOUNT) or configured_server_url()
    if not server_url:
        return True, "No online server configured"
    try:
        server_url = _normalize_server_url(server_url)
    except ValueError as exc:
        return True, f"Invalid license server URL; using offline certificate policy: {exc}"
    _write_secret(SERVER_ACCOUNT, server_url)
    try:
        refresh_online(server_url, timeout=timeout)
        return True, "Online license status refreshed"
    except Exception as exc:
        try:
            import httpx
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (401, 403, 404):
                clear_activation()
                return False, "License is suspended, revoked, expired, or no longer activated"
            if isinstance(exc, httpx.RequestError):
                return True, "License server unavailable; using offline certificate policy"
        except ImportError:
            pass
        return True, "License server unavailable; using offline certificate policy"
