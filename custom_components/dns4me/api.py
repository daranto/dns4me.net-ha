"""Minimal async client for the (undocumented) dns4me.net web API."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import struct
import time
from datetime import UTC, datetime
from typing import Any

import aiohttp
from yarl import URL

API_BASE = "https://dns4me.net/api/"
# Cookies are loaded for the site root and read back for an API URL, so
# cookies scoped to "/" as well as "/api" are both picked up.
COOKIE_LOAD_URL = URL("https://dns4me.net/")
COOKIE_READ_URL = URL("https://dns4me.net/api/user/server-status.json")

HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json;charset=utf-8",
}
TIMEOUT = aiohttp.ClientTimeout(total=20)

METHOD_EMAIL = "email"
METHOD_AUTHENTICATOR = "authenticator"


class Dns4meError(Exception):
    """Base error."""


class Dns4meConnectionError(Dns4meError):
    """Network problem or server error."""


class Dns4meAuthError(Dns4meError):
    """Not (or no longer) logged in."""


class Dns4meInvalidCode(Dns4meError):
    """The one-time code was rejected."""


class Dns4meTotpNotEnabled(Dns4meError):
    """The account does not use an authenticator app."""


def normalize_totp_secret(secret: str) -> str:
    """Return a clean base32 secret or raise ValueError."""
    clean = secret.replace(" ", "").replace("-", "").upper().rstrip("=")
    if not clean:
        raise ValueError("empty secret")
    try:
        key = base64.b32decode(clean + "=" * (-len(clean) % 8))
    except (binascii.Error, ValueError) as err:
        raise ValueError("invalid base32") from err
    if len(key) < 10:
        raise ValueError("secret too short")
    return clean


def totp(secret: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    """RFC 6238 TOTP (SHA1)."""
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    counter = int((time.time() if at is None else at) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (
        10**digits
    )
    return str(code).zfill(digits)


def server_key(kind: str, server: dict[str, Any]) -> str:
    """Stable identifier for a server entry."""
    return server.get("address") or f"{kind}:{str(server.get('name', '')).strip()}"


def parse_servers(status: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Flatten the server-status response into {key: server}."""
    servers: dict[str, dict[str, Any]] = {}
    for kind in ("dns", "proxy"):
        for server in status.get(kind) or []:
            if isinstance(server, dict) and server.get("name"):
                servers[server_key(kind, server)] = {**server, "type": kind}
    return servers


def normalize_zone(zone: dict[str, Any]) -> dict[str, Any]:
    """Same normalisation as the web console."""
    return {
        "id": zone.get("id"),
        "name": str(zone.get("name") or ""),
        "guid": str(zone.get("guid") or ""),
        "address": str(zone.get("address") or "").strip(),
        "real_address": str(zone.get("real_address") or "").strip(),
    }


def subscription_active(sub: dict[str, Any]) -> bool | None:
    """Same rule as the dns4me web app."""
    if isinstance(sub.get("service_active"), bool):
        return sub["service_active"]
    until = parse_active_until(sub)
    if until is None:
        return None
    return until > datetime.now(UTC)


def parse_active_until(sub: dict[str, Any]) -> datetime | None:
    raw = sub.get("active_until") or sub.get("activeUntil")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        value = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class Dns4meApi:
    """dns4me.net client. The session must have its own cookie jar."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        email: str,
        totp_secret: str | None = None,
    ) -> None:
        self._session = session
        self.email = email
        self.totp_secret = totp_secret

    async def _request(
        self, method: str, path: str, body: dict[str, Any] | list[Any] | None = None
    ) -> tuple[int, Any]:
        try:
            async with self._session.request(
                method, API_BASE + path, json=body, headers=HEADERS, timeout=TIMEOUT
            ) as resp:
                try:
                    data = await resp.json(content_type=None)
                except ValueError:
                    data = None
                if resp.status >= 500:
                    raise Dns4meConnectionError(f"HTTP {resp.status}")
                return resp.status, data
        except (aiohttp.ClientError, TimeoutError) as err:
            raise Dns4meConnectionError(str(err) or type(err).__name__) from err

    @staticmethod
    def _error(status: int, data: Any) -> str:
        if isinstance(data, dict) and data.get("error"):
            return str(data["error"])
        return f"HTTP {status}"

    async def start_sign_in(self) -> str:
        """Start sign-in; returns 'email' (a code was mailed) or 'authenticator'."""
        status, data = await self._request(
            "POST", "auth/sign-in/start.json", {"email": self.email}
        )
        method = data.get("method") if isinstance(data, dict) else None
        if status == 200 and method in (METHOD_EMAIL, METHOD_AUTHENTICATOR):
            return method
        raise Dns4meError(self._error(status, data))

    async def send_email_code(self) -> None:
        """Request a code by e-mail."""
        status, data = await self._request(
            "POST", "auth/send-otp.json", {"email": self.email}
        )
        if status != 200:
            raise Dns4meError(self._error(status, data))

    async def login(self, code: str, authenticator: bool) -> None:
        """Log in with a 6-digit code."""
        body: dict[str, Any] = {"email": self.email, "otp": code}
        if authenticator:
            body["method"] = METHOD_AUTHENTICATOR
        status, data = await self._request("POST", "auth/login.json", body)
        if status == 200 and isinstance(data, dict) and data.get("login") == "ok":
            return
        raise Dns4meInvalidCode(self._error(status, data))

    async def login_totp(self) -> None:
        """Log in unattended with the stored authenticator secret."""
        if not self.totp_secret:
            raise Dns4meAuthError("no authenticator secret configured")
        if await self.start_sign_in() != METHOD_AUTHENTICATOR:
            raise Dns4meTotpNotEnabled("account does not use an authenticator app")
        await self.login(totp(self.totp_secret), authenticator=True)

    async def server_status(self) -> dict[str, Any]:
        """Return the raw /user/server-status.json payload."""
        status, data = await self._request("GET", "user/server-status.json")
        if status in (401, 403):
            raise Dns4meAuthError(self._error(status, data))
        if status != 200 or not isinstance(data, dict):
            raise Dns4meError(self._error(status, data))
        if not isinstance(data.get("dns"), list) or not isinstance(
            data.get("proxy"), list
        ):
            raise Dns4meError("unexpected server-status response")
        return data

    async def _get_json(self, path: str) -> Any:
        status, data = await self._request("GET", path)
        if status in (401, 403):
            raise Dns4meAuthError(self._error(status, data))
        if status != 200:
            raise Dns4meError(self._error(status, data))
        return data

    async def subscription(self) -> dict[str, Any]:
        """Return the subscription object (unwrapped)."""
        data = await self._get_json("user/subscription.json")
        sub = data.get("subscription") if isinstance(data, dict) else None
        sub = sub if isinstance(sub, dict) else data
        if not isinstance(sub, dict):
            raise Dns4meError("unexpected subscription response")
        return sub

    async def ip_zone_status(self) -> dict[str, Any]:
        """Return {ip, registered, zones} for the caller's public IP."""
        data = await self._get_json("user/ip-zone-status.json")
        if not isinstance(data, dict) or not isinstance(data.get("ip"), str):
            raise Dns4meError("unexpected ip-zone-status response")
        return data

    async def zones(self) -> list[dict[str, Any]]:
        """All zone slots in console order ('Zone 1' = index 0), empty ones included."""
        data = await self._get_json("user/zones.json")
        if data is None:
            return []
        if not isinstance(data, list):
            raise Dns4meError("unexpected zones response")
        return [normalize_zone(z) for z in data if isinstance(z, dict)]

    async def save_zones(
        self, zones: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Save the full zone list like the console does; returns (zones, removed)."""
        payload = [
            {k: z.get(k) for k in ("id", "name", "guid", "address", "real_address")}
            for z in zones
            if z.get("name") or z.get("address") or z.get("guid") or z.get("id") is not None
        ]
        status, data = await self._request("POST", "user/zones.json", payload)  # type: ignore[arg-type]
        if status in (401, 403):
            raise Dns4meAuthError(self._error(status, data))
        if status != 200 or not isinstance(data, dict) or not isinstance(data.get("zones"), list):
            if isinstance(data, dict) and data.get("err"):
                raise Dns4meError(str(data["err"]))
            raise Dns4meError(self._error(status, data))
        removed = data.get("removed_zones")
        return (
            [normalize_zone(z) for z in data["zones"] if isinstance(z, dict)],
            [r for r in removed if isinstance(r, dict)] if isinstance(removed, list) else [],
        )

    async def set_zone_current_ip(self, zone: dict[str, Any], current_ip: str) -> None:
        """Put the caller's public IP into a zone (same call as the web console).

        dns4me takes the IP from the request itself; the expected_* fields only
        guard against the zone having changed in the meantime.
        """
        status, data = await self._request(
            "POST",
            "user/zones/current-ip.json",
            {
                "zone_id": zone.get("id"),
                "expected_ip": current_ip,
                "expected_name": zone.get("name"),
                "expected_address": zone.get("address"),
                "expected_real_address": zone.get("real_address"),
            },
        )
        if status in (401, 403):
            raise Dns4meAuthError(self._error(status, data))
        if status != 200 or not isinstance(data, dict) or data.get("updated") is not True:
            raise Dns4meError(self._error(status, data))

    def get_cookies(self) -> dict[str, str]:
        """Session cookies, for storing in the config entry."""
        return {
            name: morsel.value
            for name, morsel in self._session.cookie_jar.filter_cookies(
                COOKIE_READ_URL
            ).items()
        }

    def set_cookies(self, cookies: dict[str, str]) -> None:
        """Restore stored session cookies."""
        if cookies:
            self._session.cookie_jar.update_cookies(cookies, COOKIE_LOAD_URL)
