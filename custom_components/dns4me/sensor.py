"""Sensors: public IP, server counts, subscription end, last check."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import Dns4meConfigEntry, Dns4meCoordinator, Dns4meData
from .entity import Dns4meEntity, overview_unique_id

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class Dns4meSensorDescription(SensorEntityDescription):
    """DNS4ME sensor."""

    value_fn: Callable[[Dns4meData], str | int | datetime | None]
    attrs_fn: Callable[[Dns4meData], dict[str, Any]] | None = None


def _count(status: str) -> Dns4meSensorDescription:
    return Dns4meSensorDescription(
        key=f"servers_{status}",
        translation_key=f"servers_{status}",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.count(status),
        attrs_fn=lambda d: {"servers": d.names(status)},
    )


SENSORS: tuple[Dns4meSensorDescription, ...] = (
    Dns4meSensorDescription(
        key="public_ip",
        translation_key="public_ip",
        value_fn=lambda d: d.ip,
    ),
    _count("online"),
    _count("offline"),
    _count("unknown"),
    Dns4meSensorDescription(
        key="active_until",
        translation_key="active_until",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.active_until,
    ),
    Dns4meSensorDescription(
        key="checked_at",
        translation_key="checked_at",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.checked_at,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Dns4meConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up DNS4ME sensors."""
    coordinator = entry.runtime_data
    async_add_entities(Dns4meSensor(coordinator, desc) for desc in SENSORS)


class Dns4meSensor(Dns4meEntity, SensorEntity):
    """Value from the check page."""

    entity_description: Dns4meSensorDescription

    def __init__(
        self, coordinator: Dns4meCoordinator, description: Dns4meSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = overview_unique_id(coordinator.config_entry, description.key)

    @property
    def native_value(self) -> str | int | datetime | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator.data) if fn else None
