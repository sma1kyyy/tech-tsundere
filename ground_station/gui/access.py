"""Access checks shared by the station UI, file downloads, and API routes."""
import base64
import hmac
from ipaddress import ip_address
import os
from urllib.parse import urlsplit


def _loopback(host):
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def authorize(handler, path):
    """Return HTTP status and a public error message, or None when authorized."""
    if path == "/healthz" and handler.command == "GET":
        return None
    headers = handler.headers
    try:
        host = urlsplit("//" + headers.get("Host", ""))
        origin = headers.get("Origin")
        if origin and urlsplit(origin).netloc.lower() != host.netloc.lower():
            return 403, "Запрос с другого сайта отклонён"
        hostname = host.hostname
    except ValueError:
        return 400, "Неверный адрес запроса"
    if headers.get("Sec-Fetch-Site") == "cross-site":
        return 403, "Запрос с другого сайта отклонён"
    if path == "/api/relay/push" and handler.command == "POST":
        required = os.environ.get("RELAY_TOKEN", "").strip()
        supplied = headers.get("X-Relay-Token", "")
        if required and hmac.compare_digest(supplied.encode(), required.encode()):
            return None
        return 403, "Для ретрансляции требуется RELAY_TOKEN"

    token = os.environ.get("STATION_TOKEN", "").strip()
    if not token:
        proxied = any(header.lower().startswith(("forwarded", "x-forwarded-", "cf-"))
                      for header in headers)
        if (not proxied and _loopback(hostname) and _loopback(handler.client_address[0])
                and _loopback(handler.server.server_address[0])):
            return None
        return 403, "Для удалённого управления задайте STATION_TOKEN на станции"

    scheme, _, credential = headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "basic":
        try:
            secret = base64.b64decode(credential, validate=True)
        except ValueError:
            secret = b""
        if hmac.compare_digest(secret, b"operator:" + token.encode()):
            return None
    if scheme.lower() == "bearer" and hmac.compare_digest(credential.encode(), token.encode()):
        return None
    return 401, "Требуется пароль оператора"
