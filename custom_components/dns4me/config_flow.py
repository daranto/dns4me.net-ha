"""Config flow for DNS4ME (passwordless login: e-mail code or authenticator)."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_EMAIL, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    METHOD_AUTHENTICATOR,
    Dns4meApi,
    Dns4meConnectionError,
    Dns4meError,
    Dns4meInvalidCode,
    Dns4meTotpNotEnabled,
    normalize_totp_secret,
    parse_servers,
)
from .const import (
    CONF_CODE,
    CONF_COOKIES,
    CONF_SERVERS,
    CONF_TOTP_SECRET,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

TOTP_FIELD = {
    vol.Optional(CONF_TOTP_SECRET): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD)
    )
}
CODE_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CODE): TextSelector(
            TextSelectorConfig(type=TextSelectorType.TEXT, autocomplete="one-time-code")
        )
    }
)


def _server_options(
    servers: dict[str, dict[str, Any]], keep: list[str] | None = None
) -> list[SelectOptionDict]:
    options = [
        SelectOptionDict(
            value=key,
            label=f"{srv['name']} ({srv.get('address') or srv['type'].upper()})",
        )
        for key, srv in sorted(servers.items(), key=lambda i: (i[1]["type"], i[1]["name"]))
    ]
    for key in keep or []:
        if key not in servers:
            options.append(SelectOptionDict(value=key, label=key))
    return options


class Dns4meConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for DNS4ME."""

    VERSION = 1

    def __init__(self) -> None:
        self._api: Dns4meApi | None = None
        self._email: str = ""
        self._totp: str | None = None
        self._method: str | None = None
        self._servers: dict[str, dict[str, Any]] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> Dns4meOptionsFlow:
        return Dns4meOptionsFlow()

    async def _async_begin(self, email: str, totp_raw: str | None) -> dict[str, str]:
        """Create a client and either log in via TOTP or start the code login."""
        totp_secret = None
        if totp_raw:
            try:
                totp_secret = normalize_totp_secret(totp_raw)
            except ValueError:
                return {CONF_TOTP_SECRET: "invalid_totp_secret"}

        self._email, self._totp, self._method = email, totp_secret, None
        session = async_create_clientsession(self.hass, cookie_jar=aiohttp.CookieJar())
        self._api = Dns4meApi(session, email, totp_secret)
        try:
            if totp_secret:
                await self._api.login_totp()
            else:
                self._method = await self._api.start_sign_in()
        except Dns4meConnectionError:
            return {"base": "cannot_connect"}
        except Dns4meTotpNotEnabled:
            return {CONF_TOTP_SECRET: "totp_not_enabled"}
        except Dns4meInvalidCode:
            return {CONF_TOTP_SECRET: "totp_rejected"}
        except Dns4meError as err:
            _LOGGER.warning("DNS4ME sign-in failed: %s", err)
            return {"base": "sign_in_failed"}
        return {}

    async def _async_next(self) -> ConfigFlowResult:
        if self._method == METHOD_AUTHENTICATOR:
            return await self.async_step_app_code()
        if self._method:
            return await self.async_step_email_code()
        return await self._async_logged_in()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip().lower()
            await self.async_set_unique_id(email)
            self._abort_if_unique_id_configured()
            errors = await self._async_begin(email, user_input.get(CONF_TOTP_SECRET))
            if not errors:
                return await self._async_next()

        schema = vol.Schema(
            {
                vol.Required(CONF_EMAIL): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="email")
                ),
                **TOTP_FIELD,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                schema, {CONF_EMAIL: (user_input or {}).get(CONF_EMAIL)}
            ),
            errors=errors,
        )

    async def async_step_email_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_code_step("email_code", user_input)

    async def async_step_app_code(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_code_step("app_code", user_input)

    async def _async_code_step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        assert self._api is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            code = "".join(ch for ch in user_input[CONF_CODE] if ch.isdigit())
            if len(code) != 6:
                errors[CONF_CODE] = "invalid_code"
            else:
                try:
                    await self._api.login(code, step_id == "app_code")
                except Dns4meInvalidCode:
                    errors[CONF_CODE] = "invalid_code"
                except Dns4meConnectionError:
                    errors["base"] = "cannot_connect"
                else:
                    return await self._async_logged_in()
        return self.async_show_form(
            step_id=step_id,
            data_schema=CODE_SCHEMA,
            errors=errors,
            description_placeholders={"email": self._email},
        )

    async def _async_logged_in(self) -> ConfigFlowResult:
        assert self._api is not None
        try:
            status = await self._api.server_status()
        except Dns4meError as err:
            _LOGGER.warning("DNS4ME status request after login failed: %s", err)
            return self.async_abort(reason="cannot_connect")

        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            data = {**entry.data, CONF_COOKIES: self._api.get_cookies()}
            if self._totp:
                data[CONF_TOTP_SECRET] = self._totp
            return self.async_update_reload_and_abort(entry, data=data)

        self._servers = parse_servers(status)
        if not self._servers:
            return self.async_abort(reason="no_servers")
        return await self.async_step_servers()

    async def async_step_servers(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._api is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_SERVERS]:
                errors[CONF_SERVERS] = "no_server_selected"
            else:
                data: dict[str, Any] = {
                    CONF_EMAIL: self._email,
                    CONF_COOKIES: self._api.get_cookies(),
                }
                if self._totp:
                    data[CONF_TOTP_SECRET] = self._totp
                return self.async_create_entry(
                    title=f"DNS4ME ({self._email})",
                    data=data,
                    options={
                        CONF_SERVERS: user_input[CONF_SERVERS],
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                    },
                )

        return self.async_show_form(
            step_id="servers",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SERVERS, default=[]): SelectSelector(
                        SelectSelectorConfig(
                            options=_server_options(self._servers),
                            multiple=True,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        self._email = entry_data[CONF_EMAIL]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await self._async_begin(
                self._email, user_input.get(CONF_TOTP_SECRET)
            )
            if not errors:
                return await self._async_next()
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(TOTP_FIELD),
            errors=errors,
            description_placeholders={"email": self._email},
        )


class Dns4meOptionsFlow(OptionsFlowWithReload):
    """Choose servers and polling interval."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input[CONF_SERVERS]:
                errors[CONF_SERVERS] = "no_server_selected"
            else:
                user_input[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
                return self.async_create_entry(data=user_input)

        current = self.config_entry.options
        selected: list[str] = list(current.get(CONF_SERVERS, []))
        coordinator = getattr(self.config_entry, "runtime_data", None)
        servers = coordinator.data.servers if coordinator and coordinator.data else {}

        schema = vol.Schema(
            {
                vol.Required(CONF_SERVERS, default=selected): SelectSelector(
                    SelectSelectorConfig(
                        options=_server_options(servers, keep=selected),
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=30,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
