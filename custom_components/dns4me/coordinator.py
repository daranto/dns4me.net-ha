"""Data update coordinator for DNS4ME."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    Dns4meApi,
    Dns4meAuthError,
    Dns4meConnectionError,
    Dns4meError,
    parse_active_until,
    parse_servers,
    subscription_active,
)
from .const import CONF_COOKIES, DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type Dns4meConfigEntry = ConfigEntry[Dns4meCoordinator]


def zone_label(index: int, zone: dict[str, Any]) -> str:
    name = str(zone.get("name") or "").strip()
    return f"{index + 1} ({name})" if name else str(index + 1)


class ZoneRejected(Exception):
    """dns4me refused the address (e.g. non-residential IP)."""

    def __init__(self, number: int, address: str, reason: str) -> None:
        super().__init__(reason)
        self.number = number
        self.address = address
        self.reason = reason


class ZoneNotFound(Exception):
    """No zone with that name or slot number."""

    def __init__(self, zone_ref: str, available: list[str]) -> None:
        super().__init__(zone_ref)
        self.zone_ref = zone_ref
        self.available = available


@dataclass
class Dns4meData:
    """Everything the dns4me.net/check page shows."""

    servers: dict[str, dict[str, Any]]
    checked_at: datetime | None
    # Account (None = could not be determined)
    account_active: bool | None = None
    paid: bool | None = None
    active_until: datetime | None = None
    # Current connection of the HA host
    ip: str | None = None
    ip_registered: bool | None = None
    zones: list[dict[str, Any]] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for s in self.servers.values() if s.get("status") == status)

    def names(self, status: str) -> list[str]:
        return sorted(s["name"] for s in self.servers.values() if s.get("status") == status)

    @property
    def problems(self) -> list[str]:
        """Account and IP checks of the page's 'A few things need attention'.

        The page's 'DNS4ME DNS' tile is left out on purpose: it tests the DNS
        resolver of whatever asks, which for HA says nothing about the devices.
        """
        checks = {
            "account_active": self.account_active,
            "paid": self.paid,
            "ip_registered": self.ip_registered,
        }
        return [name for name, ok in checks.items() if ok is False]


class Dns4meCoordinator(DataUpdateCoordinator[Dns4meData]):
    """Polls the dns4me.net endpoints behind the check page."""

    config_entry: Dns4meConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: Dns4meConfigEntry, api: Dns4meApi
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.api = api

    async def _async_with_login[T](self, call: Callable[[], Awaitable[T]]) -> T:
        """Run an API call; on an expired session sign in again via TOTP once."""
        try:
            return await call()
        except Dns4meAuthError:
            if not self.api.totp_secret:
                raise ConfigEntryAuthFailed(
                    "DNS4ME session expired, please sign in again"
                ) from None
        _LOGGER.debug("DNS4ME session expired, signing in with authenticator code")
        try:
            await self.api.login_totp()
            return await call()
        except Dns4meConnectionError:
            raise
        except Dns4meError as err:
            raise ConfigEntryAuthFailed(f"DNS4ME automatic sign-in failed: {err}") from err

    async def _async_fetch_status(self) -> dict[str, Any]:
        return await self._async_with_login(self.api.server_status)

    async def _async_find_zone(
        self, zone_ref: str
    ) -> tuple[list[dict[str, Any]], int]:
        """Load all zone slots and resolve zone_ref to a slot index.

        zone_ref may be a zone name, a slot number ("3") or "Zone 3".
        """
        zones = await self._async_with_login(self.api.zones)
        ref = zone_ref.strip()
        folded = ref.casefold()
        for index, zone in enumerate(zones):
            if zone["name"].strip() and zone["name"].strip().casefold() == folded:
                return zones, index
        number = folded.removeprefix("zone").strip()
        if number.isdigit() and 1 <= int(number) <= len(zones):
            return zones, int(number) - 1
        raise ZoneNotFound(zone_ref, [zone_label(i, z) for i, z in enumerate(zones)])

    async def async_set_zone_current_ip(self, zone_ref: str) -> dict[str, Any]:
        """Put HA's current public IP into a zone (like 'Add current IP')."""
        zones, index = await self._async_find_zone(zone_ref)
        zone = zones[index]
        status = await self._async_with_login(self.api.ip_zone_status)
        ip: str = status["ip"]
        result = {
            "zone_number": index + 1,
            "zone": zone["name"],
            "ip": ip,
            "previous_address": zone["address"],
            "changed": False,
        }
        if ip in (zone["address"], zone["real_address"]):
            return result

        if zone.get("id") not in (None, 0, "0", ""):
            await self._async_with_login(
                lambda: self.api.set_zone_current_ip(zone, ip)
            )
        else:
            # Empty slot without an id: the console saves the list instead.
            await self._async_save_zone(zones, index, address=ip)
        result["changed"] = True
        await self.async_request_refresh()
        return result

    async def async_set_zone(
        self, zone_ref: str, name: str | None = None, address: str | None = None
    ) -> dict[str, Any]:
        """Set name and/or address (IP or DynDNS hostname) of one zone slot."""
        zones, index = await self._async_find_zone(zone_ref)
        zone = zones[index]
        result = {
            "zone_number": index + 1,
            "previous_name": zone["name"],
            "previous_address": zone["address"],
            "name": zone["name"] if name is None else name.strip(),
            "address": zone["address"] if address is None else address.strip(),
            "changed": False,
        }
        if (result["name"], result["address"]) == (zone["name"], zone["address"]):
            return result
        saved = await self._async_save_zone(
            zones, index, name=result["name"], address=result["address"]
        )
        result["name"], result["address"] = saved["name"], saved["address"]
        result["real_address"] = saved["real_address"]
        result["changed"] = True
        await self.async_request_refresh()
        return result

    async def _async_save_zone(
        self,
        zones: list[dict[str, Any]],
        index: int,
        name: str | None = None,
        address: str | None = None,
    ) -> dict[str, Any]:
        new = [dict(z) for z in zones]
        if name is not None:
            new[index]["name"] = name
        if address is not None and address != new[index]["address"]:
            new[index]["address"] = address
            new[index]["real_address"] = ""  # dns4me resolves it again
        target = new[index]

        saved, removed = await self._async_with_login(lambda: self.api.save_zones(new))
        for rejected in removed:
            if (target["address"] and rejected.get("address") == target["address"]) or (
                target["name"] and rejected.get("name") == target["name"]
            ):
                raise ZoneRejected(
                    index + 1, target["address"], str(rejected.get("reason") or "")
                )
        if index < len(saved):
            return saved[index]
        return target

    async def _async_update_data(self) -> Dns4meData:
        try:
            raw = await self._async_fetch_status()
        except Dns4meConnectionError as err:
            raise UpdateFailed(f"Cannot reach dns4me.net: {err}") from err
        except Dns4meError as err:
            raise UpdateFailed(str(err)) from err

        # Logged in now; the remaining checks are optional extras.
        sub, zone = await asyncio.gather(
            self.api.subscription(),
            self.api.ip_zone_status(),
            return_exceptions=True,
        )

        cookies = self.api.get_cookies()
        if cookies and cookies != self.config_entry.data.get(CONF_COOKIES):
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, CONF_COOKIES: cookies},
            )

        checked_at = raw.get("checked_at")
        data = Dns4meData(
            servers=parse_servers(raw),
            checked_at=dt_util.parse_datetime(checked_at) if isinstance(checked_at, str) else None,
        )

        if isinstance(sub, dict):
            data.account_active = subscription_active(sub)
            data.active_until = parse_active_until(sub)
            is_trial = sub.get("is_trial")
            if data.account_active is False:
                data.paid = False
            elif data.account_active and isinstance(is_trial, bool):
                data.paid = not is_trial
        elif isinstance(sub, BaseException):
            _LOGGER.debug("DNS4ME subscription check failed: %s", sub)

        if isinstance(zone, dict):
            data.ip = zone.get("ip")
            data.ip_registered = zone.get("registered") if isinstance(zone.get("registered"), bool) else None
            data.zones = [
                {**z, "number": i + 1}
                for i, z in enumerate(zone.get("zones") or [])
                if isinstance(z, dict)
            ]
        elif isinstance(zone, BaseException):
            _LOGGER.debug("DNS4ME IP zone check failed: %s", zone)

        return data
