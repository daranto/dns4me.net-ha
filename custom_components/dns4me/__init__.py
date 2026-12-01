"""The DNS4ME integration."""

from __future__ import annotations

import aiohttp

from homeassistant.const import CONF_EMAIL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import Dns4meApi
from .const import CONF_COOKIES, CONF_TOTP_SECRET, DOMAIN
from .coordinator import Dns4meConfigEntry, Dns4meCoordinator
from .frontend import async_register_card
from .services import async_setup_services

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register service actions and the Lovelace card, independent of config entries."""
    async_setup_services(hass)
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: Dns4meConfigEntry) -> bool:
    """Set up DNS4ME from a config entry."""
    # Own cookie jar: the login session must not leak into HA's shared session.
    # HA detaches this session itself when the entry is unloaded.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.CookieJar())

    api = Dns4meApi(session, entry.data[CONF_EMAIL], entry.data.get(CONF_TOTP_SECRET))
    api.set_cookies(entry.data.get(CONF_COOKIES, {}))

    coordinator = Dns4meCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Dns4meConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
