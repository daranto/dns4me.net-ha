"""Constants for the DNS4ME integration."""

from typing import Final

DOMAIN: Final = "dns4me"

CONF_TOTP_SECRET: Final = "totp_secret"
CONF_COOKIES: Final = "cookies"
CONF_SERVERS: Final = "servers"
CONF_CODE: Final = "code"

DEFAULT_SCAN_INTERVAL: Final = 300
MIN_SCAN_INTERVAL: Final = 60
MAX_SCAN_INTERVAL: Final = 3600

CHECK_URL: Final = "https://dns4me.net/check"
