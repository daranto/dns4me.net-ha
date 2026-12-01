/*
 * DNS4ME card for Home Assistant – shipped with the dns4me custom integration.
 * Finds its entities by platform/translation_key, so no entity config is needed.
 */
const CARD_VERSION = "1.1.0";

const STRINGS = {
  de: {
    title: "DNS4ME",
    ok: "Alles in Ordnung",
    attention: "Handlungsbedarf",
    unavailable: "Nicht verfügbar",
    account: "Konto",
    active: "Aktiv",
    inactive: "Inaktiv",
    until: "bis {date}",
    plan: "Abo",
    paid: "Bezahlt",
    trial: "Testphase / unbezahlt",
    ip: "Öffentliche IP",
    registered: "In Zone registriert",
    not_registered: "In keiner Zone",
    servers: "Server",
    online: "online",
    offline: "offline",
    unknown: "unbekannt",
    no_selected: "Keine Server ausgewählt (Integration → Konfigurieren).",
    zones: "IP-Zonen",
    zone: "Zone {n}",
    empty: "leer",
    current_ip: "aktuelle IP",
    set_ip: "Aktuelle IP setzen",
    setting: "Wird gesetzt …",
    confirm_overwrite: "Zone {n}{name} enthält {address}.\nMit der aktuellen IP {ip} überschreiben?",
    zone_set: "Zone {n}: aktuelle IP {ip} gesetzt",
    zone_unchanged: "Zone {n} enthält bereits die aktuelle IP",
    checked: "Server geprüft {when}",
    refresh: "Check erneut ausführen",
    p_account_active: "Konto nicht aktiv",
    p_paid: "Kein bezahltes Konto",
    p_ip_registered: "Öffentliche IP {ip} ist in keiner IP-Zone",
    p_servers_offline: "Offline: {names}",
    not_found: "Keine DNS4ME-Integration gefunden. Richte sie unter Einstellungen → Geräte & Dienste ein.",
    cfg_device: "DNS4ME-Konto (leer = automatisch)",
    cfg_title: "Titel",
    cfg_show_servers: "Server anzeigen",
    cfg_show_zones: "IP-Zonen anzeigen",
  },
  en: {
    title: "DNS4ME",
    ok: "All good",
    attention: "Needs attention",
    unavailable: "Unavailable",
    account: "Account",
    active: "Active",
    inactive: "Inactive",
    until: "until {date}",
    plan: "Plan",
    paid: "Paid",
    trial: "Trial / unpaid",
    ip: "Public IP",
    registered: "Registered in a zone",
    not_registered: "Not in any zone",
    servers: "Servers",
    online: "online",
    offline: "offline",
    unknown: "unknown",
    no_selected: "No servers selected (integration → Configure).",
    zones: "IP access zones",
    zone: "Zone {n}",
    empty: "empty",
    current_ip: "current IP",
    set_ip: "Set current IP",
    setting: "Setting …",
    confirm_overwrite: "Zone {n}{name} contains {address}.\nReplace it with the current IP {ip}?",
    zone_set: "Zone {n}: current IP {ip} set",
    zone_unchanged: "Zone {n} already has the current IP",
    checked: "Servers checked {when}",
    refresh: "Run check again",
    p_account_active: "Account not active",
    p_paid: "No paid account",
    p_ip_registered: "Public IP {ip} is not in any IP zone",
    p_servers_offline: "Offline: {names}",
    not_found: "No DNS4ME integration found. Set it up under Settings → Devices & services.",
    cfg_device: "DNS4ME account (empty = automatic)",
    cfg_title: "Title",
    cfg_show_servers: "Show servers",
    cfg_show_zones: "Show IP zones",
  },
};

const ROLES = {
  binary_sensor: ["account_active", "paid", "ip_registered", "attention"],
  sensor: [
    "public_ip",
    "servers_online",
    "servers_offline",
    "servers_unknown",
    "active_until",
    "checked_at",
  ],
  button: ["run_check"],
};

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );

function lang(hass) {
  const l = (hass?.locale?.language || hass?.language || "en").toLowerCase();
  return l.startsWith("de") ? "de" : "en";
}

function tr(hass, key, vars = {}) {
  const s = STRINGS[lang(hass)][key] ?? STRINGS.en[key] ?? key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? ""));
}

function relTime(hass, iso) {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "–";
  const diff = (t - Date.now()) / 1000;
  const rtf = new Intl.RelativeTimeFormat(hass?.locale?.language || "en", { numeric: "auto" });
  const abs = Math.abs(diff);
  if (abs < 60) return rtf.format(Math.round(diff), "second");
  if (abs < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  return rtf.format(Math.round(diff / 86400), "day");
}

function fmtDate(hass, iso) {
  const t = Date.parse(iso);
  if (!Number.isFinite(t)) return "";
  return new Date(t).toLocaleDateString(hass?.locale?.language || "en", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

/** Collect the DNS4ME entities of one device, keyed by role. */
function findEntities(hass, wantedDevice) {
  const all = Object.values(hass.entities || {}).filter((e) => e.platform === "dns4me");
  const deviceId = wantedDevice || all.find((e) => e.device_id)?.device_id;
  if (!deviceId) return null;
  const found = { deviceId, servers: [] };
  for (const entry of all) {
    if (entry.device_id !== deviceId) continue;
    const domain = entry.entity_id.split(".")[0];
    const key = entry.translation_key;
    if (key && ROLES[domain]?.includes(key)) found[key] = entry.entity_id;
    else if (domain === "binary_sensor" && !key) found.servers.push(entry.entity_id);
  }
  return found;
}

class Dns4meCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._busy = new Set();
    this._signature = "";
    this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "device_id", selector: { device: { integration: "dns4me" } } },
        { name: "title", selector: { text: {} } },
        {
          type: "grid",
          name: "",
          schema: [
            { name: "show_servers", selector: { boolean: {} } },
            { name: "show_zones", selector: { boolean: {} } },
          ],
        },
      ],
      computeLabel: (schema) => {
        const hass = document.querySelector("home-assistant")?.hass;
        return tr(hass, `cfg_${schema.name === "device_id" ? "device" : schema.name}`);
      },
    };
  }

  static getStubConfig() {
    return { show_servers: true, show_zones: true };
  }

  setConfig(config) {
    this._config = { show_servers: true, show_zones: true, ...(config || {}) };
    this._signature = "";
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  connectedCallback() {
    // keep the relative times fresh
    this._timer = setInterval(() => {
      this._signature = "";
      this._render();
    }, 30000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  _state(id) {
    return id ? this._hass.states[id] : undefined;
  }

  _ok(state) {
    return state && !["unavailable", "unknown"].includes(state.state);
  }

  _serverName(state) {
    const name = state.attributes.friendly_name || state.entity_id;
    const device = this._hass.devices?.[this._ents.deviceId];
    const prefix = device?.name_by_user || device?.name;
    return prefix && name.startsWith(prefix + " ") ? name.slice(prefix.length + 1) : name;
  }

  _render() {
    if (!this._hass || !this._config) return;
    const hass = this._hass;
    this._ents = findEntities(hass, this._config.device_id);
    const ids = this._ents
      ? [
          ...Object.values(ROLES).flat().map((k) => this._ents[k]),
          ...this._ents.servers,
        ].filter(Boolean)
      : [];
    const signature = [
      lang(hass),
      JSON.stringify(this._config),
      [...this._busy].join(","),
      ...ids.map((id) => `${id}:${hass.states[id]?.last_updated}:${hass.states[id]?.state}`),
    ].join("|");
    if (signature === this._signature) return;
    this._signature = signature;

    this.shadowRoot.innerHTML = `<style>${STYLE}</style>${
      this._ents ? this._renderCard() : `<ha-card><div class="notfound">${esc(tr(hass, "not_found"))}</div></ha-card>`
    }`;
  }

  _renderCard() {
    const hass = this._hass;
    const e = this._ents;
    const s = (k) => this._state(e[k]);
    const T = (k, v) => esc(tr(hass, k, v));

    const attention = s("attention");
    const problems = attention?.attributes?.problems || [];
    const offlineSelected = attention?.attributes?.offline_servers || [];
    const ipState = s("ip_registered");
    const publicIp = this._ok(s("public_ip")) ? s("public_ip").state : ipState?.attributes?.ip;
    const device = hass.devices?.[e.deviceId];
    const subtitle = (device?.name_by_user || device?.name || "").replace(/^DNS4ME\s*/i, "").replace(/^\((.*)\)$/, "$1");

    const statusChip = !this._ok(attention)
      ? `<span class="chip neutral"><ha-icon icon="mdi:help-circle-outline"></ha-icon>${T("unavailable")}</span>`
      : attention.state === "on"
        ? `<span class="chip warn"><ha-icon icon="mdi:alert-circle-outline"></ha-icon>${T("attention")}</span>`
        : `<span class="chip good"><ha-icon icon="mdi:check-circle-outline"></ha-icon>${T("ok")}</span>`;

    const problemText = (p) =>
      p === "servers_offline"
        ? T("p_servers_offline", { names: offlineSelected.join(", ") })
        : T(`p_${p}`, { ip: publicIp || "–" });
    const problemList = problems.length
      ? `<ul class="problems">${problems
          .map((p) => `<li><ha-icon icon="mdi:alert-outline"></ha-icon><span>${problemText(p)}</span></li>`)
          .join("")}</ul>`
      : "";

    // --- tiles ---------------------------------------------------------
    const tile = (entityId, icon, label, value, sub, tone) => `
      <button class="tile ${tone}" data-action="more-info" data-entity="${esc(entityId || "")}">
        <ha-icon class="tile-icon" icon="${icon}"></ha-icon><span class="dot"></span>
        <div class="tile-label">${esc(label)}</div>
        <div class="tile-value">${esc(value)}</div>
        <div class="tile-sub">${esc(sub || "")}</div>
      </button>`;
    const bin = (k) => (this._ok(s(k)) ? s(k).state === "on" : null);
    const tone = (v) => (v === null ? "neutral" : v ? "good" : "warn");
    const until = this._ok(s("active_until")) ? fmtDate(hass, s("active_until").state) : "";
    const tiles = [
      tile(e.account_active, "mdi:account-check-outline", tr(hass, "account"),
        bin("account_active") === null ? tr(hass, "unavailable") : bin("account_active") ? tr(hass, "active") : tr(hass, "inactive"),
        until ? tr(hass, "until", { date: until }) : "", tone(bin("account_active"))),
      tile(e.paid, "mdi:credit-card-outline", tr(hass, "plan"),
        bin("paid") === null ? tr(hass, "unavailable") : bin("paid") ? tr(hass, "paid") : tr(hass, "trial"),
        "", tone(bin("paid"))),
      tile(e.ip_registered || e.public_ip, "mdi:ip-network-outline", tr(hass, "ip"),
        publicIp || tr(hass, "unavailable"),
        bin("ip_registered") === null ? "" : bin("ip_registered") ? tr(hass, "registered") : tr(hass, "not_registered"),
        tone(bin("ip_registered"))),
    ].join("");

    // --- servers -------------------------------------------------------
    let servers = "";
    if (this._config.show_servers) {
      const count = (k) => (this._ok(s(k)) ? s(k).state : "–");
      const offlineAll = s("servers_offline")?.attributes?.servers || [];
      const pills = `
        <span class="pill good" data-action="more-info" data-entity="${esc(e.servers_online || "")}">${esc(count("servers_online"))} ${T("online")}</span>
        <span class="pill ${count("servers_offline") !== "0" ? "bad" : "neutral"}" title="${esc(offlineAll.join(", "))}" data-action="more-info" data-entity="${esc(e.servers_offline || "")}">${esc(count("servers_offline"))} ${T("offline")}</span>
        <span class="pill neutral" data-action="more-info" data-entity="${esc(e.servers_unknown || "")}">${esc(count("servers_unknown"))} ${T("unknown")}</span>`;
      const rank = (st) => (st?.state === "off" ? 0 : st?.state === "on" ? 2 : 1);
      const rows = e.servers
        .map((id) => this._state(id))
        .filter(Boolean)
        .sort((a, b) => rank(a) - rank(b) || this._serverName(a).localeCompare(this._serverName(b)))
        .map((st) => {
          const status = st.state === "on" ? "online" : st.state === "off" ? "offline" : "unknown";
          const last = st.attributes.last_check;
          return `
            <button class="row" data-action="more-info" data-entity="${esc(st.entity_id)}">
              <span class="status-dot ${status}"></span>
              <span class="row-main">
                <span class="row-title">${esc(this._serverName(st))}</span>
                <span class="row-sub">${esc(st.attributes.address || "")}${last ? ` · ${esc(relTime(hass, last))}` : ""}</span>
              </span>
              <span class="badge ${status}">${T(status)}</span>
            </button>`;
        })
        .join("");
      servers = `
        <div class="section">
          <div class="section-head"><span>${T("servers")}</span><span class="pills">${pills}</span></div>
          ${rows || `<div class="hint">${T("no_selected")}</div>`}
        </div>`;
    }

    // --- zones ---------------------------------------------------------
    let zones = "";
    const zoneList = ipState?.attributes?.zones || [];
    if (this._config.show_zones && zoneList.length) {
      const rows = zoneList
        .map((z, i) => {
          const n = z.number || i + 1;
          const isCurrent = !!publicIp && (z.address === publicIp || z.real_address === publicIp);
          const busy = this._busy.has(`zone-${n}`);
          const resolved = z.real_address && z.real_address !== z.address ? ` → ${z.real_address}` : "";
          return `
            <div class="row zone ${isCurrent ? "current" : ""}">
              <span class="zone-num">${String(n).padStart(2, "0")}</span>
              <span class="row-main">
                <span class="row-title">${z.name ? esc(z.name) : T("zone", { n })}</span>
                <span class="row-sub">${z.address ? esc(z.address + resolved) : T("empty")}</span>
              </span>
              ${
                isCurrent
                  ? `<span class="badge online"><ha-icon icon="mdi:check"></ha-icon>${T("current_ip")}</span>`
                  : `<button class="action" data-action="set-zone" data-zone="${n}" ${busy || !publicIp ? "disabled" : ""}>
                       <ha-icon icon="${busy ? "mdi:loading" : "mdi:map-marker-plus-outline"}" class="${busy ? "spin" : ""}"></ha-icon>
                       ${busy ? T("setting") : T("set_ip")}
                     </button>`
              }
            </div>`;
        })
        .join("");
      zones = `
        <div class="section">
          <div class="section-head"><span>${T("zones")}</span></div>
          ${rows}
        </div>`;
    }

    // --- footer --------------------------------------------------------
    const checked = s("checked_at");
    const refreshing = this._busy.has("refresh");
    const footer = `
      <div class="footer">
        <span>${this._ok(checked) ? T("checked", { when: relTime(hass, checked.state) }) : ""}</span>
        ${
          e.run_check
            ? `<button class="action" data-action="refresh" ${refreshing ? "disabled" : ""}>
                 <ha-icon icon="mdi:refresh" class="${refreshing ? "spin" : ""}"></ha-icon>${T("refresh")}
               </button>`
            : ""
        }
      </div>`;

    return `
      <ha-card>
        <div class="header">
          <div class="logo"><ha-icon icon="mdi:dns-outline"></ha-icon></div>
          <div class="heading">
            <div class="title">${esc(this._config.title || tr(hass, "title"))}</div>
            ${subtitle ? `<div class="subtitle">${esc(subtitle)}</div>` : ""}
          </div>
          ${statusChip}
        </div>
        ${problemList}
        <div class="tiles">${tiles}</div>
        ${servers}
        ${zones}
        ${footer}
      </ha-card>`;
  }

  async _onClick(ev) {
    const target = ev.composedPath().find((el) => el.dataset?.action);
    if (!target || target.disabled) return;
    const action = target.dataset.action;
    if (action === "more-info" && target.dataset.entity) {
      this.dispatchEvent(
        new CustomEvent("hass-more-info", {
          detail: { entityId: target.dataset.entity },
          bubbles: true,
          composed: true,
        })
      );
    } else if (action === "refresh") {
      await this._run("refresh", () =>
        this._hass.callService("button", "press", { entity_id: this._ents.run_check })
      );
    } else if (action === "set-zone") {
      await this._setZone(Number(target.dataset.zone));
    }
  }

  async _setZone(n) {
    const hass = this._hass;
    const zone = (this._state(this._ents.ip_registered)?.attributes?.zones || []).find(
      (z, i) => (z.number || i + 1) === n
    );
    const ip = this._state(this._ents.public_ip)?.state;
    if (zone?.address && !window.confirm(
      tr(hass, "confirm_overwrite", { n, name: zone.name ? ` (${zone.name})` : "", address: zone.address, ip })
    )) return;
    const entryId = hass.devices?.[this._ents.deviceId]?.config_entries?.[0];
    await this._run(`zone-${n}`, async () => {
      const result = await hass.callWS({
        type: "call_service",
        domain: "dns4me",
        service: "set_zone_current_ip",
        service_data: { zone: String(n), ...(entryId ? { config_entry_id: entryId } : {}) },
        return_response: true,
      });
      const resp = result?.response || {};
      this._toast(
        resp.changed === false
          ? tr(hass, "zone_unchanged", { n })
          : tr(hass, "zone_set", { n, ip: resp.ip || ip || "" })
      );
    });
  }

  async _run(key, fn) {
    this._busy.add(key);
    this._signature = "";
    this._render();
    try {
      await fn();
    } catch (err) {
      this._toast(err?.message || String(err));
    } finally {
      this._busy.delete(key);
      this._signature = "";
      this._render();
    }
  }

  _toast(message) {
    this.dispatchEvent(
      new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true })
    );
  }
}

const STYLE = `
  :host {
    --d4m-good: var(--success-color, #2e7d32);
    --d4m-warn: var(--warning-color, #f9a825);
    --d4m-bad: var(--error-color, #c62828);
    --d4m-muted: var(--secondary-text-color);
    --d4m-soft: var(--secondary-background-color, rgba(127,127,127,.08));
  }
  ha-card { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
  .notfound { color: var(--d4m-muted); }
  button { font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; text-align: left; }
  button:disabled { cursor: default; opacity: .6; }
  ha-icon { --mdc-icon-size: 18px; flex: none; }

  .header { display: flex; align-items: center; gap: 12px; }
  .logo { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center;
    background: color-mix(in srgb, var(--primary-color) 14%, transparent); color: var(--primary-color); }
  .logo ha-icon { --mdc-icon-size: 22px; }
  .heading { flex: 1; min-width: 0; }
  .title { font-size: 1.15rem; font-weight: 600; line-height: 1.3; }
  .subtitle { color: var(--d4m-muted); font-size: .85rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .chip { display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px; border-radius: 999px;
    font-size: .8rem; font-weight: 600; white-space: nowrap; }
  .chip ha-icon { --mdc-icon-size: 16px; }
  .good { --tone: var(--d4m-good); }
  .warn { --tone: var(--d4m-warn); }
  .bad { --tone: var(--d4m-bad); }
  .neutral { --tone: var(--d4m-muted); }
  .chip, .pill, .badge { color: var(--tone); background: color-mix(in srgb, var(--tone) 14%, transparent); }

  .problems { list-style: none; margin: 0; padding: 10px 12px; border-radius: 12px; display: flex; flex-direction: column; gap: 6px;
    background: color-mix(in srgb, var(--d4m-warn) 12%, transparent); border: 1px solid color-mix(in srgb, var(--d4m-warn) 35%, transparent); }
  .problems li { display: flex; gap: 8px; align-items: flex-start; font-size: .9rem; }
  .problems ha-icon { color: var(--d4m-warn); margin-top: 1px; }

  ha-card { container-type: inline-size; }
  .tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; }
  .tile { border: 1px solid var(--divider-color); border-radius: 12px; padding: 12px; min-width: 0;
    display: grid; grid-template-columns: 1fr auto; row-gap: 2px;
    grid-template-areas: "icon dot" "label label" "value value" "sub sub"; }
  .tile:hover, .row[data-action]:hover { background: var(--d4m-soft); }
  .tile-icon { grid-area: icon; color: var(--d4m-muted); margin-bottom: 6px; }
  .dot { grid-area: dot; width: 9px; height: 9px; border-radius: 50%; background: var(--tone); align-self: start; margin-top: 4px; }
  .tile-label { grid-area: label; color: var(--d4m-muted); font-size: .8rem; }
  .tile-value { grid-area: value; font-weight: 600; font-size: 1rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tile-sub { grid-area: sub; color: var(--d4m-muted); font-size: .8rem; min-height: 1em; }
  /* narrow card (phone, small column): tiles become compact rows */
  @container (max-width: 460px) {
    .tiles { grid-template-columns: 1fr; gap: 8px; }
    .tile { grid-template-columns: auto 1fr auto; column-gap: 12px; padding: 10px 12px;
      grid-template-areas: "icon label dot" "icon value dot" "icon sub dot"; }
    .tile-icon { margin: 0; align-self: center; }
    .dot { align-self: center; margin: 0; }
    .tile-sub:empty { display: none; }
  }

  .section { display: flex; flex-direction: column; gap: 4px; }
  .section-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    font-weight: 600; padding: 4px 0 6px; border-top: 1px solid var(--divider-color); padding-top: 12px; }
  .pills { display: flex; gap: 6px; flex-wrap: wrap; }
  .pill { font-size: .75rem; font-weight: 600; padding: 3px 9px; border-radius: 999px; cursor: pointer; }

  .row { display: flex; align-items: center; gap: 12px; padding: 8px; border-radius: 10px; width: 100%; box-sizing: border-box; }
  .row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .row-title { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row-sub { color: var(--d4m-muted); font-size: .8rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .status-dot { width: 10px; height: 10px; border-radius: 50%; flex: none; background: var(--d4m-muted); }
  .status-dot.online { background: var(--d4m-good); box-shadow: 0 0 0 3px color-mix(in srgb, var(--d4m-good) 20%, transparent); }
  .status-dot.offline { background: var(--d4m-bad); box-shadow: 0 0 0 3px color-mix(in srgb, var(--d4m-bad) 20%, transparent); }
  .badge { display: inline-flex; align-items: center; gap: 4px; font-size: .75rem; font-weight: 600; padding: 3px 9px; border-radius: 999px; white-space: nowrap; }
  .badge ha-icon { --mdc-icon-size: 14px; }
  .badge.online { --tone: var(--d4m-good); }
  .badge.offline { --tone: var(--d4m-bad); }
  .badge.unknown { --tone: var(--d4m-muted); }
  .hint { color: var(--d4m-muted); font-size: .85rem; padding: 4px 8px; }

  .zone-num { width: 30px; height: 30px; border-radius: 8px; display: grid; place-items: center; flex: none;
    font-size: .8rem; font-weight: 700; color: var(--primary-color); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .zone.current .zone-num { color: var(--d4m-good); background: color-mix(in srgb, var(--d4m-good) 14%, transparent); }

  .action { display: inline-flex; align-items: center; gap: 6px; padding: 6px 12px; border-radius: 999px; white-space: nowrap;
    font-size: .8rem; font-weight: 600; color: var(--primary-color); border: 1px solid color-mix(in srgb, var(--primary-color) 45%, transparent); }
  .action:not(:disabled):hover { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
  .spin { animation: d4m-spin 1s linear infinite; }
  @keyframes d4m-spin { to { transform: rotate(360deg); } }

  .footer { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
    color: var(--d4m-muted); font-size: .8rem; border-top: 1px solid var(--divider-color); padding-top: 12px; }
`;

if (!customElements.get("dns4me-card")) {
  customElements.define("dns4me-card", Dns4meCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "dns4me-card",
    name: "DNS4ME",
    description: "Status, Server und IP-Zonen deines DNS4ME-Kontos.",
    preview: true,
    documentationURL: "https://dns4me.net/check",
  });
  console.info(`%c DNS4ME-CARD %c ${CARD_VERSION} `, "background:#1e88e5;color:#fff;font-weight:700", "");
}
