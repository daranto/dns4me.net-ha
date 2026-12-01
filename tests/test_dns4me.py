"""Tests for the DNS4ME integration."""

import base64
from datetime import timedelta

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.dns4me.api import (
    Dns4meAuthError,
    Dns4meInvalidCode,
    Dns4meTotpNotEnabled,
    normalize_totp_secret,
    parse_servers,
    totp,
)
from custom_components.dns4me.const import DOMAIN

from .conftest import STATUS

SECRET = base64.b32encode(b"12345678901234567890").decode()


def test_totp_rfc6238() -> None:
    assert totp(SECRET, at=59, digits=8) == "94287082"
    assert totp(SECRET, at=1111111109, digits=8) == "07081804"


def test_normalize_secret() -> None:
    assert normalize_totp_secret("gezd gnbv gy3t qojq gezd gnbv gy3t qojq") == SECRET.rstrip("=")
    for bad in ("", "abc!", "AAAA"):
        try:
            normalize_totp_secret(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_parse_servers() -> None:
    servers = parse_servers(STATUS)
    assert servers["52.29.2.17"]["name"] == "HESSEN, DE"
    assert servers["52.29.2.17"]["type"] == "dns"


async def test_flow_email_code(hass: HomeAssistant, mock_api) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": " Me@Example.com "})
    assert result["step_id"] == "email_code"

    mock_api.login.side_effect = Dns4meInvalidCode("bad")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "111111"})
    assert result["errors"] == {"code": "invalid_code"}

    mock_api.login.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "123 456"})
    mock_api.login.assert_awaited_with("123456", False)
    assert result["step_id"] == "servers"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"servers": []})
    assert result["errors"] == {"servers": "no_server_selected"}

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"servers": ["52.29.2.17"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.unique_id == "me@example.com"
    assert entry.data == {"email": "me@example.com", "cookies": {"session": "abc"}}
    assert entry.options == {"servers": ["52.29.2.17"], "scan_interval": 300}

    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get("binary_sensor.dns4me_me_example_com_hessen_de")
    assert state is not None, hass.states.async_entity_ids("binary_sensor")
    assert state.state == "off"
    assert state.attributes["address"] == "52.29.2.17"
    assert state.attributes["device_class"] == "connectivity"
    # only the selected server becomes a server entity (+4 overview sensors)
    assert "binary_sensor.dns4me_me_example_com_london_uk" not in hass.states.async_entity_ids("binary_sensor")
    assert len(hass.states.async_entity_ids("binary_sensor")) == 5


async def test_flow_totp(hass: HomeAssistant, mock_api) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "me@example.com", "totp_secret": "not base32!"}
    )
    assert result["errors"] == {"totp_secret": "invalid_totp_secret"}

    mock_api.login_totp.side_effect = Dns4meTotpNotEnabled("x")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "me@example.com", "totp_secret": SECRET}
    )
    assert result["errors"] == {"totp_secret": "totp_not_enabled"}

    mock_api.login_totp.side_effect = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"email": "me@example.com", "totp_secret": SECRET}
    )
    assert result["step_id"] == "servers"
    mock_api.start_sign_in.assert_not_awaited()
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"servers": ["52.29.2.17", "1.2.3.4"]})
    assert result["result"].data["totp_secret"] == SECRET.rstrip("=")


async def test_flow_authenticator_code(hass: HomeAssistant, mock_api) -> None:
    mock_api.start_sign_in.return_value = "authenticator"
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"email": "me@example.com"})
    assert result["step_id"] == "app_code"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "654321"})
    mock_api.login.assert_awaited_with("654321", True)
    assert result["step_id"] == "servers"


def _entry(hass: HomeAssistant, **data) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="me@example.com",
        title="DNS4ME (me@example.com)",
        data={"email": "me@example.com", "cookies": {"session": "old"}, **data},
        options={"servers": ["52.29.2.17", "1.2.3.4"], "scan_interval": 300},
    )
    entry.add_to_hass(hass)
    return entry


async def test_session_expired_without_totp_starts_reauth(hass: HomeAssistant, mock_api) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.dns4me_me_example_com_london_uk").state == "on"
    # cookies refreshed -> stored
    assert entry.data["cookies"] == {"session": "abc"}

    mock_api.server_status.side_effect = Dns4meAuthError("expired")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=301))
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows and flows[0]["context"]["source"] == "reauth"
    assert hass.states.get("binary_sensor.dns4me_me_example_com_london_uk").state == "unavailable"

    # complete reauth with an e-mail code
    mock_api.server_status.side_effect = None
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], {})
    assert result["step_id"] == "email_code"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"code": "123456"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reauth_successful"


async def test_session_expired_with_totp_relogs(hass: HomeAssistant, mock_api) -> None:
    mock_api.totp_secret = SECRET
    entry = _entry(hass, totp_secret=SECRET)
    mock_api.server_status.side_effect = [Dns4meAuthError("expired"), STATUS]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    mock_api.login_totp.assert_awaited_once()
    assert entry.state is ConfigEntryState.LOADED
    assert not hass.config_entries.flow.async_progress_by_handler(DOMAIN)


async def test_options_flow_removes_deselected(hass: HomeAssistant, mock_api) -> None:
    entry = _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert len(hass.states.async_entity_ids("binary_sensor")) == 6

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"servers": ["52.29.2.17"], "scan_interval": 120}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {"servers": ["52.29.2.17"], "scan_interval": 120}
    assert entry.runtime_data.update_interval == timedelta(seconds=120)
    servers = [e for e in hass.states.async_entity_ids("binary_sensor") if hass.states.get(e).attributes.get("device_class") == "connectivity"]
    assert servers == ["binary_sensor.dns4me_me_example_com_hessen_de"]
    # overview entities survive the deselection
    assert len(hass.states.async_entity_ids("binary_sensor")) == 5


async def test_overview_entities(hass: HomeAssistant, mock_api) -> None:
    from homeassistant.helpers import entity_registry as er

    entry = _entry(hass)
    # an old installation still has the retired "DNS4ME DNS in use" sensor
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "binary_sensor", DOMAIN, "me@example.com_overview_dns_used", config_entry=entry
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def st(entity_id):
        state = hass.states.get(entity_id)
        assert state is not None, sorted(hass.states.async_entity_ids())
        return state

    p = "dns4me_me_example_com"
    assert st(f"binary_sensor.{p}_account_active").state == "on"
    assert st(f"binary_sensor.{p}_account_active").attributes["active_until"].startswith("2027-06-01")
    assert st(f"binary_sensor.{p}_paid_account").state == "on"
    assert st(f"binary_sensor.{p}_ip_registered").state == "off"
    assert st(f"binary_sensor.{p}_ip_registered").attributes["zones"][0]["name"] == "Home"
    assert registry.async_get(old.entity_id) is None
    assert hass.states.get(old.entity_id) is None
    assert not [e for e in hass.states.async_entity_ids() if "dns_in_use" in e]
    attention = st(f"binary_sensor.{p}_needs_attention")
    assert attention.state == "on"
    assert attention.attributes["problems"] == ["ip_registered", "servers_offline"]
    assert attention.attributes["offline_servers"] == ["HESSEN, DE"]
    assert st(f"sensor.{p}_public_ip_address").state == "203.0.113.7"
    assert st(f"sensor.{p}_servers_online").state == "1"
    assert st(f"sensor.{p}_servers_offline").state == "1"
    assert st(f"sensor.{p}_servers_offline").attributes["servers"] == ["HESSEN, DE"]
    assert st(f"sensor.{p}_servers_unknown").state == "0"
    assert st(f"sensor.{p}_active_until").state == "2027-06-01T00:00:00+00:00"

    # an optional check failing only makes its own entity unavailable
    mock_api.ip_zone_status.side_effect = Dns4meAuthError("nope")
    mock_api.server_status.reset_mock()
    await hass.services.async_call("button", "press", {"entity_id": f"button.{p}_run_check_again"}, blocking=True)
    await hass.async_block_till_done()
    mock_api.server_status.assert_awaited_once()
    assert st(f"binary_sensor.{p}_ip_registered").state == "unavailable"
    # IP check unknown now, but the selected server is still offline
    assert st(f"binary_sensor.{p}_needs_attention").state == "on"
    assert st(f"binary_sensor.{p}_needs_attention").attributes["problems"] == ["servers_offline"]
    assert st(f"binary_sensor.{p}_hessen_de").state == "off"

    # server back online -> no problem; an unselected server going offline doesn't count
    import copy

    status = copy.deepcopy(STATUS)
    status["dns"][0]["status"] = "online"
    status["dns"].append({"name": "PARIS, FR", "address": "9.9.9.9", "status": "offline", "last_check": None})
    mock_api.server_status.return_value = status
    await hass.services.async_call("button", "press", {"entity_id": f"button.{p}_run_check_again"}, blocking=True)
    await hass.async_block_till_done()
    attention = st(f"binary_sensor.{p}_needs_attention")
    assert attention.state == "off"
    assert attention.attributes == {**attention.attributes, "problems": [], "offline_servers": []}
    assert st(f"sensor.{p}_servers_offline").state == "1"  # counts all servers


def test_subscription_rules() -> None:
    from custom_components.dns4me.api import subscription_active

    assert subscription_active({"service_active": False, "active_until": "2099-01-01T00:00:00Z"}) is False
    assert subscription_active({"active_until": "2099-01-01T00:00:00Z"}) is True
    assert subscription_active({"active_until": "2000-01-01T00:00:00Z"}) is False
    assert subscription_active({}) is None


ZONES = [
    {"id": 11, "name": "Home", "guid": "g1", "address": "", "real_address": ""},
    {"id": 12, "name": "Papa", "guid": "g2", "address": "papa.dyndns.org", "real_address": "198.51.100.20"},
    {"id": None, "name": "", "guid": "", "address": "", "real_address": ""},
]


async def _setup_with_zones(hass, mock_api, **data):
    import copy

    mock_api.zones.return_value = copy.deepcopy(ZONES)
    mock_api.save_zones.side_effect = lambda zones: (zones, [])
    entry = _entry(hass, **data)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_set_zone_current_ip(hass: HomeAssistant, mock_api) -> None:
    import pytest
    from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

    entry = await _setup_with_zones(hass, mock_api)

    # by name, case-insensitive, without config_entry_id (only one account)
    resp = await hass.services.async_call(
        DOMAIN, "set_zone_current_ip", {"zone": "home"}, blocking=True, return_response=True
    )
    assert resp == {"zone_number": 1, "zone": "Home", "ip": "203.0.113.7", "previous_address": "", "changed": True}
    zone, ip = mock_api.set_zone_current_ip.await_args.args
    assert zone["id"] == 11 and ip == "203.0.113.7"
    mock_api.save_zones.assert_not_called()

    # unnamed slot 3 has no id -> saved via the zone list, by number
    mock_api.set_zone_current_ip.reset_mock()
    resp = await hass.services.async_call(
        DOMAIN, "set_zone_current_ip", {"zone": "Zone 3", "config_entry_id": entry.entry_id},
        blocking=True, return_response=True,
    )
    assert resp["zone_number"] == 3 and resp["changed"] is True
    mock_api.set_zone_current_ip.assert_not_awaited()
    saved = mock_api.save_zones.call_args.args[0]
    assert [z["address"] for z in saved] == ["", "papa.dyndns.org", "203.0.113.7"]

    # IP already in zone (real_address of a hostname) -> no write
    mock_api.save_zones.reset_mock()
    mock_api.ip_zone_status.return_value = {**mock_api.ip_zone_status.return_value, "ip": "198.51.100.20"}
    resp = await hass.services.async_call(
        DOMAIN, "set_zone_current_ip", {"zone": 2}, blocking=True, return_response=True
    )
    assert resp["changed"] is False
    mock_api.save_zones.assert_not_called()
    mock_api.set_zone_current_ip.assert_not_awaited()

    with pytest.raises(ServiceValidationError) as exc:
        await hass.services.async_call(DOMAIN, "set_zone_current_ip", {"zone": "Büro"}, blocking=True)
    assert exc.value.translation_key == "zone_not_found"
    assert exc.value.translation_placeholders["available"] == "1 (Home), 2 (Papa), 3"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "set_zone_current_ip", {"zone": "4"}, blocking=True)

    mock_api.set_zone_current_ip.side_effect = Dns4meInvalidCode("boom")
    with pytest.raises(HomeAssistantError) as exc:
        await hass.services.async_call(DOMAIN, "set_zone_current_ip", {"zone": "Home"}, blocking=True)
    assert exc.value.translation_key == "zone_update_failed"

    # expired session without TOTP -> error + reauth flow
    mock_api.set_zone_current_ip.side_effect = None
    mock_api.zones.side_effect = Dns4meAuthError("expired")
    with pytest.raises(HomeAssistantError) as exc:
        await hass.services.async_call(DOMAIN, "set_zone_current_ip", {"zone": "Home"}, blocking=True)
    assert exc.value.translation_key == "auth_failed"
    await hass.async_block_till_done()
    assert hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]["context"]["source"] == "reauth"


async def test_set_zone(hass: HomeAssistant, mock_api) -> None:
    import pytest
    import voluptuous as vol
    from homeassistant.exceptions import HomeAssistantError

    await _setup_with_zones(hass, mock_api)

    # name + hostname for the unnamed slot 3
    resp = await hass.services.async_call(
        DOMAIN, "set_zone", {"zone": 3, "name": "Oma", "address": " oma.dyndns.org "},
        blocking=True, return_response=True,
    )
    assert resp["zone_number"] == 3 and resp["name"] == "Oma" and resp["address"] == "oma.dyndns.org"
    assert resp["changed"] is True
    saved = mock_api.save_zones.call_args.args[0]
    assert saved[2]["name"] == "Oma" and saved[2]["address"] == "oma.dyndns.org"
    # other slots are sent back unchanged (ids and guids kept)
    assert saved[1] == ZONES[1] and saved[0] == ZONES[0]

    # rename only, address kept
    resp = await hass.services.async_call(
        DOMAIN, "set_zone", {"zone": "Papa", "name": "Papa & Mama"}, blocking=True, return_response=True
    )
    assert resp["name"] == "Papa & Mama" and resp["address"] == "papa.dyndns.org"
    assert mock_api.save_zones.call_args.args[0][1]["real_address"] == "198.51.100.20"

    # nothing changes -> no save
    mock_api.save_zones.reset_mock()
    resp = await hass.services.async_call(
        DOMAIN, "set_zone", {"zone": "2", "address": "papa.dyndns.org"}, blocking=True, return_response=True
    )
    assert resp["changed"] is False
    mock_api.save_zones.assert_not_called()

    # name or address required
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(DOMAIN, "set_zone", {"zone": "1"}, blocking=True)

    # dns4me rejects the address
    mock_api.save_zones.side_effect = lambda zones: (
        zones, [{"name": "Home", "address": "8.8.8.8", "reason": "non_residential_ip"}]
    )
    with pytest.raises(HomeAssistantError) as exc:
        await hass.services.async_call(DOMAIN, "set_zone", {"zone": "1", "address": "8.8.8.8"}, blocking=True)
    assert exc.value.translation_key == "zone_rejected_non_residential"
    assert exc.value.translation_placeholders["number"] == "1"


async def test_service_relogin_with_totp(hass: HomeAssistant, mock_api) -> None:
    mock_api.totp_secret = SECRET
    await _setup_with_zones(hass, mock_api, totp_secret=SECRET)
    mock_api.set_zone_current_ip.side_effect = [Dns4meAuthError("expired"), None]
    resp = await hass.services.async_call(
        DOMAIN, "set_zone_current_ip", {"zone": "Home"}, blocking=True, return_response=True
    )
    assert resp["changed"] is True
    mock_api.login_totp.assert_awaited_once()
    assert mock_api.set_zone_current_ip.await_count == 2


async def test_card_registration(hass: HomeAssistant) -> None:
    from pathlib import Path
    from unittest.mock import AsyncMock, MagicMock, patch

    from custom_components.dns4me.frontend import async_register_card

    # without frontend nothing happens (and nothing breaks)
    await async_register_card(hass)

    hass.http = MagicMock()
    hass.http.async_register_static_paths = AsyncMock()
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await async_register_card(hass)

    assert add_js.call_args.args[1] == "/dns4me_static/dns4me-card.js?v=1.1.0"
    static = hass.http.async_register_static_paths.call_args.args[0][0]
    assert static.url_path == "/dns4me_static"
    assert (Path(static.path) / "dns4me-card.js").is_file()
