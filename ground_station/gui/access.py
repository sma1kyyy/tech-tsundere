"""Проверки доступа к наземной станции."""
import base64
import hmac
from ipaddress import ip_address
from urllib.parse import urlsplit


def _is_loopback(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def check_request_origin(handler) -> bool:
    if handler.headers.get("Sec-Fetch-Site") == "cross-site":
        return False

    origin = handler.headers.get("Origin")
    if origin is None:
        return True
    try:
        parsed_origin = urlsplit(origin)
        request_host = urlsplit("//" + handler.headers.get("Host", ""))
        return (parsed_origin.scheme in ("http", "https")
                and bool(request_host.hostname)
                and parsed_origin.netloc.lower() == request_host.netloc.lower())
    except ValueError:
        return False


def check_operator_access(handler, token: str) -> bool:
    if not token:
        try:
            hostname = urlsplit("//" + handler.headers.get("Host", "")).hostname
        except ValueError:
            return False
        forwarded = any(name.lower().startswith(("forwarded", "x-forwarded-", "cf-"))
                        for name in handler.headers)
        return (not forwarded and _is_loopback(hostname)
                and _is_loopback(handler.client_address[0])
                and _is_loopback(handler.server.server_address[0]))

    scheme, _, credentials = handler.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "basic":
        try:
            password = base64.b64decode(credentials, validate=True)
        except (ValueError, UnicodeError):
            return False
        return hmac.compare_digest(password, b"operator:" + token.encode())
    return scheme.lower() == "bearer" and hmac.compare_digest(credentials.encode(), token.encode())
