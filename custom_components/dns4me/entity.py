"""Base entity for DNS4ME."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CHECK_URL, DOMAIN
from .coordinator import Dns4meConfigEntry, Dns4meCoordinator


def overview_unique_id(entry: Dns4meConfigEntry, key: str) -> str:
    return f"{entry.unique_id}_overview_{key}"


class Dns4meEntity(CoordinatorEntity[Dns4meCoordinator]):
    """Common device info for all DNS4ME entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: Dns4meCoordinator) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
            name=entry.title,
            manufacturer="DNS4ME",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=CHECK_URL,
        )
