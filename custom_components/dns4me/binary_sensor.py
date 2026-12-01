"""Binary sensors: check-page overview plus one connectivity sensor per server."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_SERVERS
from .coordinator import Dns4meConfigEntry, Dns4meCoordinator, Dns4meData
from .entity import Dns4meEntity, overview_unique_id

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class Dns4meBinarySensorDescription(BinarySensorEntityDescription):
    """Overview binary sensor."""

    value_fn: Callable[[Dns4meData], bool | None]
    attrs_fn: Callable[[Dns4meData], dict[str, Any]] | None = None


OVERVIEW: tuple[Dns4meBinarySensorDescription, ...] = (
    Dns4meBinarySensorDescription(
        key="account_active",
        translation_key="account_active",
        value_fn=lambda d: d.account_active,
        attrs_fn=lambda d: {"active_until": d.active_until.isoformat() if d.active_until else None},
    ),
    Dns4meBinarySensorDescription(
        key="paid",
        translation_key="paid",
        value_fn=lambda d: d.paid,
    ),
    Dns4meBinarySensorDescription(
        key="ip_registered",
        translation_key="ip_registered",
        value_fn=lambda d: d.ip_registered,
        attrs_fn=lambda d: {
            "ip": d.ip,
            "zones": [
                {k: z.get(k) for k in ("number", "name", "address", "real_address")}
                for z in d.zones
            ],
        },
    ),
)

ATTENTION_KEY = "attention"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Dns4meConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up DNS4ME binary sensors."""
    coordinator = entry.runtime_data
    keys: list[str] = entry.options.get(CONF_SERVERS) or list(coordinator.data.servers)

    # Remove binary sensors that no longer exist: deselected servers and
    # retired overview tiles (e.g. the old "DNS4ME DNS in use" sensor).
    wanted = {_server_unique_id(entry, key) for key in keys}
    wanted |= {overview_unique_id(entry, d.key) for d in OVERVIEW}
    wanted.add(overview_unique_id(entry, ATTENTION_KEY))
    registry = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg_entry.domain == "binary_sensor" and reg_entry.unique_id not in wanted:
            registry.async_remove(reg_entry.entity_id)

    entities: list[BinarySensorEntity] = [
        Dns4meOverviewBinarySensor(coordinator, desc) for desc in OVERVIEW
    ]
    entities.append(Dns4meAttentionSensor(coordinator, keys))
    entities.extend(Dns4meServerSensor(coordinator, key) for key in keys)
    async_add_entities(entities)


def _server_unique_id(entry: Dns4meConfigEntry, key: str) -> str:
    return f"{entry.unique_id}_{key}"


class Dns4meOverviewBinarySensor(Dns4meEntity, BinarySensorEntity):
    """One tile of the check page."""

    entity_description: Dns4meBinarySensorDescription

    def __init__(
        self, coordinator: Dns4meCoordinator, description: Dns4meBinarySensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = overview_unique_id(coordinator.config_entry, description.key)

    @property
    def available(self) -> bool:
        return (
            super().available
            and self.entity_description.value_fn(self.coordinator.data) is not None
        )

    @property
    def is_on(self) -> bool | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator.data) if fn else None


class Dns4meAttentionSensor(Dns4meEntity, BinarySensorEntity):
    """Problem if an account/IP check fails or a selected server is offline."""

    _attr_translation_key = ATTENTION_KEY
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: Dns4meCoordinator, server_keys: list[str]) -> None:
        super().__init__(coordinator)
        self._server_keys = server_keys
        self._attr_unique_id = overview_unique_id(coordinator.config_entry, ATTENTION_KEY)

    def _offline_servers(self) -> list[str]:
        servers = self.coordinator.data.servers
        return sorted(
            servers[key]["name"]
            for key in self._server_keys
            if key in servers and servers[key].get("status") == "offline"
        )

    def _problems(self) -> list[str]:
        problems = list(self.coordinator.data.problems)
        if self._offline_servers():
            problems.append("servers_offline")
        return problems

    @property
    def is_on(self) -> bool:
        return bool(self._problems())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"problems": self._problems(), "offline_servers": self._offline_servers()}


class Dns4meServerSensor(Dns4meEntity, BinarySensorEntity):
    """Online/offline state of one DNS4ME server."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator: Dns4meCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        server = coordinator.data.servers.get(key) or {}
        self._attr_name = server.get("name", key)
        self._attr_unique_id = _server_unique_id(coordinator.config_entry, key)

    @property
    def _server(self) -> dict[str, Any] | None:
        return self.coordinator.data.servers.get(self._key)

    @property
    def available(self) -> bool:
        server = self._server
        return (
            super().available
            and server is not None
            and server.get("status") in ("online", "offline")
        )

    @property
    def is_on(self) -> bool | None:
        server = self._server
        return None if server is None else server.get("status") == "online"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        server = self._server or {}
        checked_at = self.coordinator.data.checked_at
        return {
            "address": server.get("address"),
            "status": server.get("status"),
            "type": server.get("type"),
            "last_check": server.get("last_check"),
            "checked_at": checked_at.isoformat() if checked_at else None,
        }
