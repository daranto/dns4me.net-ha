"""Fixtures for DNS4ME tests."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

STATUS = {
    "checked_at": "2026-12-01T19:00:00Z",
    "dns": [
        {"name": "HESSEN, DE", "address": "52.29.2.17", "status": "offline", "last_check": "2026-12-01T18:59:00Z"},
        {"name": "LONDON, UK", "address": "1.2.3.4", "status": "online", "last_check": "2026-12-01T18:59:00Z"},
    ],
    "proxy": [],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_api():
    """Patch the API client everywhere it is constructed."""
    api = MagicMock()
    api.totp_secret = None
    api.start_sign_in = AsyncMock(return_value="email")
    api.login = AsyncMock()
    api.login_totp = AsyncMock()
    api.server_status = AsyncMock(return_value=STATUS)
    api.get_cookies = MagicMock(return_value={"session": "abc"})
    api.subscription = AsyncMock(
        return_value={"service_active": True, "is_trial": False, "active_until": "2027-06-01T00:00:00Z"}
    )
    api.ip_zone_status = AsyncMock(
        return_value={"ip": "203.0.113.7", "registered": False, "zones": [{"id": 1, "name": "Home", "address": "198.51.100.1"}]}
    )
    api.set_zone_current_ip = AsyncMock()
    api.zones = AsyncMock(return_value=[])
    api.save_zones = AsyncMock(side_effect=lambda zones: (zones, []))
    with (
        patch("custom_components.dns4me.config_flow.Dns4meApi", return_value=api),
        patch("custom_components.dns4me.Dns4meApi", return_value=api),
    ):
        yield api
