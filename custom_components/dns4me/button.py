"""'Run check again' button."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import Dns4meConfigEntry, Dns4meCoordinator
from .entity import Dns4meEntity, overview_unique_id

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Dns4meConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the refresh button."""
    async_add_entities([Dns4meRefreshButton(entry.runtime_data)])


class Dns4meRefreshButton(Dns4meEntity, ButtonEntity):
    """Re-run all checks now."""

    _attr_translation_key = "run_check"

    def __init__(self, coordinator: Dns4meCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = overview_unique_id(coordinator.config_entry, "run_check")

    async def async_press(self) -> None:
        await self.coordinator.async_refresh()
