"""Service actions for DNS4ME IP access zones."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv

from .api import Dns4meError
from .const import DOMAIN
from .coordinator import Dns4meConfigEntry, Dns4meCoordinator, ZoneNotFound, ZoneRejected

SERVICE_SET_ZONE_CURRENT_IP = "set_zone_current_ip"
SERVICE_SET_ZONE = "set_zone"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_ZONE = "zone"
ATTR_NAME = "name"
ATTR_ADDRESS = "address"

ZONE_REF = vol.All(vol.Coerce(str), vol.Length(min=1))

SET_ZONE_CURRENT_IP_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_ZONE): ZONE_REF,
    }
)
SET_ZONE_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            vol.Required(ATTR_ZONE): ZONE_REF,
            vol.Optional(ATTR_NAME): vol.All(vol.Coerce(str), vol.Length(max=64)),
            vol.Optional(ATTR_ADDRESS): vol.All(vol.Coerce(str), vol.Length(max=253)),
        }
    ),
    cv.has_at_least_one_key(ATTR_NAME, ATTR_ADDRESS),
)

REJECTION_KEYS = {
    "non_residential_ip": "zone_rejected_non_residential",
    "invalid_ip": "zone_rejected_invalid",
}


def _get_entry(hass: HomeAssistant, entry_id: str | None) -> Dns4meConfigEntry:
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_not_found"
            )
    else:
        entries = hass.config_entries.async_entries(DOMAIN)
        if len(entries) != 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_required"
            )
        entry = entries[0]
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"title": entry.title},
        )
    return entry


async def _async_run(
    call: ServiceCall,
    action: Callable[[Dns4meCoordinator], Awaitable[dict[str, Any]]],
) -> ServiceResponse:
    """Resolve the account, run the zone action and map errors."""
    entry = _get_entry(call.hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
    zone_ref: str = call.data[ATTR_ZONE]
    try:
        return await action(entry.runtime_data)
    except ZoneNotFound as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="zone_not_found",
            translation_placeholders={
                "zone": err.zone_ref,
                "available": ", ".join(err.available) or "-",
            },
        ) from err
    except ZoneRejected as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=REJECTION_KEYS.get(err.reason, "zone_rejected"),
            translation_placeholders={
                "number": str(err.number),
                "address": err.address,
                "reason": err.reason or "-",
            },
        ) from err
    except ConfigEntryAuthFailed as err:
        entry.async_start_reauth(call.hass)
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="auth_failed"
        ) from err
    except Dns4meError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="zone_update_failed",
            translation_placeholders={"zone": zone_ref, "error": str(err)},
        ) from err


async def _async_set_zone_current_ip(call: ServiceCall) -> ServiceResponse:
    zone_ref: str = call.data[ATTR_ZONE]
    return await _async_run(call, lambda c: c.async_set_zone_current_ip(zone_ref))


async def _async_set_zone(call: ServiceCall) -> ServiceResponse:
    zone_ref: str = call.data[ATTR_ZONE]
    return await _async_run(
        call,
        lambda c: c.async_set_zone(
            zone_ref, name=call.data.get(ATTR_NAME), address=call.data.get(ATTR_ADDRESS)
        ),
    )


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's service actions."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_ZONE_CURRENT_IP,
        _async_set_zone_current_ip,
        schema=SET_ZONE_CURRENT_IP_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_ZONE,
        _async_set_zone,
        schema=SET_ZONE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
