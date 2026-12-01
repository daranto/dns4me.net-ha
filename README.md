# DNS4ME for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![GitHub Release](https://img.shields.io/github/v/release/daranto/dns4me.net-ha)](https://github.com/daranto/dns4me.net-ha/releases)
[![Validate](https://github.com/daranto/dns4me.net-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/daranto/dns4me.net-ha/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**[English](#english)** · **[Deutsch](#deutsch)**

---

## English

Custom integration for Home Assistant that monitors your [DNS4ME](https://dns4me.net) account:
server status as on [dns4me.net/check](https://dns4me.net/check), account and IP checks, a problem sensor,
service actions for the IP access zones and its own dashboard card.

Every selected server becomes a binary sensor (device class *connectivity*): **Connected** = online, **Disconnected** = offline.

> Unofficial project, not affiliated with DNS4ME. It uses the internal web API of dns4me.net (see [Note](#note)).

### Installation

#### Via HACS (recommended)

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=daranto&repository=dns4me.net-ha&category=integration)

Or manually in HACS:

1. In HACS, open **⋮ → Custom repositories** (top right).
2. Enter `https://github.com/daranto/dns4me.net-ha`, type **Integration**, **Add**.
3. Search for **DNS4ME** in HACS and **Download** it.
4. Restart Home Assistant.

#### Manual

Copy the folder `custom_components/dns4me` from the [latest release](https://github.com/daranto/dns4me.net-ha/releases/latest) to `/config/custom_components/dns4me` and restart Home Assistant.

### Setup

*Settings → Devices & services → Add integration → DNS4ME*

1. Enter the e-mail address of your DNS4ME account.
   - **With authenticator key (recommended):** if your DNS4ME account uses an authenticator app, enter its base32 secret key. Home Assistant then signs in again on its own when the session expires.
   - **Without key:** DNS4ME sends a 6-digit code by e-mail (or asks for the code from your app), which you enter in the next step.
2. Select the servers to monitor, e.g. *HESSEN, DE (52.29.2.17)*.

Under **Configure** you can change the server selection and the update interval (default 300 s).

If the session expires and no authenticator key is stored, Home Assistant shows *Reauthentication required*; sign in there with a new code.

### Dashboard card

The integration ships the **DNS4ME** card (`custom:dns4me-card`) and registers it in the frontend by itself, no resource or separate frontend download needed. Reload the browser once after installing.

*Edit dashboard → Add card → "DNS4ME"*, or in YAML:

```yaml
type: custom:dns4me-card
# all optional:
device_id: abc123…   # with several DNS4ME accounts; picked automatically otherwise
title: DNS4ME
show_servers: true
show_zones: true
```

The card shows:

- **Header:** overall status ("All good" / "Needs attention") with the list of problems
- **Tiles:** account (active until …), plan (paid), public IP (registered in a zone)
- **Servers:** online/offline/unknown counters (offline names as tooltip) and the selected servers with status, address and last check; offline servers first
- **IP zones:** all three slots with name and address (resolved IP for dynamic DNS hostnames). The zone holding the current IP is marked; the others get a **Set current IP** button, which asks before replacing an existing address.
- **Footer:** time of the last server check and **Run check again**

Clicking a tile, counter or server opens its more-info dialog with history. On narrow screens the tiles stack. Colours follow your HA theme, the language follows HA (English/German).

### Overview and problem sensor

The DNS4ME device also has the values of the check page: *Account active*, *Paid account*, *IP registered*, *Public IP address*, *Servers online/offline/unknown*, *Active until*, *Last server check* and the *Run check again* button.

**Needs attention** (device class *problem*) is on as soon as one of these applies:

- account not active (`account_active`) or not paid (`paid`)
- public IP not in any IP zone (`ip_registered`)
- one of the **selected** servers is offline (`servers_offline`, names in the attribute `offline_servers`)

Servers with status *unknown* and servers you did not select do not count. The check page's "DNS4ME DNS" tile is left out on purpose: it tests the DNS resolver of whatever device asks, which for HA only says something about Home Assistant itself.

### Service actions for IP zones

The three zones from [IP access zones](https://dns4me.net/user-console/ip-access-zones) can be addressed by number (`1`–`3` or `Zone 3`) or by name, also when a zone has no name. `config_entry_id` can be left out when only one account is configured. Both actions return a response (`response_variable`) with `zone_number`, old and new address and `changed`; if everything is already set, they write nothing.

**`dns4me.set_zone_current_ip`** puts Home Assistant's current public IP into the zone, like "Add current IP" in the console.

Example: whenever the current IP is not registered in any zone any more (e.g. after your ISP assigned a new one), put it into zone 2:

```yaml
alias: DNS4ME – keep zone 2 on the current IP
mode: single
max_exceeded: silent
triggers:
  - trigger: state
    entity_id: binary_sensor.dns4me_YOUR_ACCOUNT_ip_registered
    to: "off"
  - trigger: homeassistant
    event: start
conditions:
  - condition: state
    entity_id: binary_sensor.dns4me_YOUR_ACCOUNT_ip_registered
    state: "off"
actions:
  - action: dns4me.set_zone_current_ip
    data:
      zone: "2"
```

**`dns4me.set_zone`** sets name and/or address (IP or dynamic DNS hostname) of a zone. A field you leave out stays unchanged, empty text clears it.

```yaml
action: dns4me.set_zone
data:
  zone: "3"
  name: Parents
  address: parents.dyndns.org
```

If DNS4ME rejects an address (e.g. "not a residential IP" or "could not be resolved"), the action fails with exactly that message.

### Server sensor attributes

| Attribute | Meaning |
|---|---|
| `address` | IP address of the server |
| `status` | `online` / `offline` / `unknown` (the sensor is unavailable while `unknown`) |
| `type` | `dns` or `proxy` |
| `last_check` | last check of the server by DNS4ME |
| `checked_at` | time of the status response |

### Note

The integration uses the internal web API of dns4me.net (`/api/user/…`), the same one the website uses. There is no official documentation for it; if DNS4ME changes the API, the integration may break.

### License

[MIT](LICENSE)

---

## Deutsch

Custom-Integration für Home Assistant, die dein [DNS4ME](https://dns4me.net)-Konto überwacht:
Serverstatus wie auf [dns4me.net/check](https://dns4me.net/check), Konto- und IP-Prüfung, ein Problem-Sensor,
Service-Actions für die IP-Zonen und eine eigene Dashboard-Karte.

Jeder ausgewählte Server wird ein Binärsensor (Geräteklasse *Konnektivität*): **Verbunden** = online, **Getrennt** = offline.

> Inoffizielles Projekt, nicht mit DNS4ME verbunden. Es nutzt die interne Web-API von dns4me.net (siehe [Hinweis](#hinweis)).

### Installation

#### Über HACS (empfohlen)

[![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=daranto&repository=dns4me.net-ha&category=integration)

Oder von Hand in HACS:

1. In HACS oben rechts **⋮ → Benutzerdefinierte Repositories** öffnen.
2. Repository `https://github.com/daranto/dns4me.net-ha` eintragen, Typ **Integration**, **Hinzufügen**.
3. **DNS4ME** in HACS suchen, **Herunterladen**.
4. Home Assistant neu starten.

#### Manuell

Den Ordner `custom_components/dns4me` aus dem [neuesten Release](https://github.com/daranto/dns4me.net-ha/releases/latest) nach `/config/custom_components/dns4me` kopieren und Home Assistant neu starten.

### Einrichtung

*Einstellungen → Geräte & Dienste → Integration hinzufügen → DNS4ME*

1. E-Mail-Adresse des DNS4ME-Kontos eingeben.
   - **Mit Authenticator-Schlüssel (empfohlen):** Nutzt dein DNS4ME-Konto eine Authenticator-App, trag deren Base32-Schlüssel ein. Home Assistant meldet sich dann bei abgelaufener Session selbst neu an.
   - **Ohne Schlüssel:** DNS4ME schickt einen 6-stelligen Code per E-Mail (oder fragt nach dem Code aus der App), den du im nächsten Schritt eingibst.
2. Die zu überwachenden Server auswählen, z. B. *HESSEN, DE (52.29.2.17)*.

Unter **Konfigurieren** lassen sich Serverauswahl und Abfrageintervall (Standard 300 s) ändern.

Läuft die Session ab und ist kein Authenticator-Schlüssel hinterlegt, meldet Home Assistant *Erneute Authentifizierung erforderlich*. Dort meldest du dich mit einem neuen Code an.

### Dashboard-Karte

Die Integration bringt die Karte **DNS4ME** (`custom:dns4me-card`) mit und meldet sie selbst im Frontend an. Du musst keine Ressource anlegen und nichts extra installieren. Nach der Installation einmal die Browserseite neu laden.

*Dashboard bearbeiten → Karte hinzufügen → „DNS4ME“* oder per YAML:

```yaml
type: custom:dns4me-card
# alles optional:
device_id: abc123…   # bei mehreren DNS4ME-Konten; sonst automatisch
title: DNS4ME
show_servers: true
show_zones: true
```

Die Karte zeigt:

- **Kopf:** Gesamtstatus („Alles in Ordnung“ / „Handlungsbedarf“) mit der Liste der Probleme
- **Kacheln:** Konto (aktiv bis …), Abo (bezahlt), öffentliche IP (in Zone registriert)
- **Server:** online/offline/unbekannt als Zähler (Offline-Namen per Tooltip), dazu die ausgewählten Server mit Status, Adresse und letzter Prüfung. Offline-Server stehen oben.
- **IP-Zonen:** alle drei Plätze mit Name und Adresse (bei DynDNS mit aufgelöster IP). Die Zone mit der aktuellen IP ist markiert, die anderen haben einen Knopf **Aktuelle IP setzen**. Steht in der Zone schon eine andere Adresse, fragt die Karte vorher nach.
- **Fuß:** Zeit der letzten Serverprüfung und **Check erneut ausführen**

Ein Klick auf eine Kachel, einen Zähler oder einen Server öffnet die Detailansicht mit Verlauf. Auf schmalen Bildschirmen stehen die Kacheln untereinander. Die Farben kommen aus deinem HA-Theme, die Sprache folgt der HA-Sprache (Deutsch/Englisch).

### Übersicht und Problem-Sensor

Am DNS4ME-Gerät gibt es außerdem die Werte der Check-Seite: *Konto aktiv*, *Bezahltes Konto*, *IP registriert*, *Öffentliche IP-Adresse*, *Server online/offline/unbekannt*, *Aktiv bis*, *Letzte Serverprüfung* und den Knopf *Check erneut ausführen*.

**Handlungsbedarf** (Geräteklasse *Problem*) ist an, sobald eines davon zutrifft:

- Konto nicht aktiv (`account_active`) oder nicht bezahlt (`paid`)
- öffentliche IP in keiner IP-Zone (`ip_registered`)
- einer der **ausgewählten** Server ist offline (`servers_offline`, Namen im Attribut `offline_servers`)

Server mit Status *unknown* und nicht ausgewählte Server zählen nicht. Die Kachel „DNS4ME DNS“ der Check-Seite fehlt bewusst: Sie prüft den DNS-Server des anfragenden Geräts, bei HA also nur den von Home Assistant selbst.

### Service-Actions für IP-Zonen

Die drei Zonen aus [IP access zones](https://dns4me.net/user-console/ip-access-zones) lassen sich per Nummer (`1`–`3` oder `Zone 3`) oder per Name ansprechen, auch wenn eine Zone keinen Namen hat. `config_entry_id` kann weggelassen werden, wenn nur ein Konto eingerichtet ist. Beide Actions liefern eine Antwort (`response_variable`) mit `zone_number`, alter und neuer Adresse und `changed`. Ist schon alles so eingestellt, schreiben sie nichts.

**`dns4me.set_zone_current_ip`** trägt die aktuelle öffentliche IP von Home Assistant in die Zone ein, wie „Add current IP“ in der Konsole.

Beispiel: Sobald die aktuelle IP in keiner Zone mehr steht (z. B. nach neuer IP vom Provider), wird sie in Zone 2 eingetragen:

```yaml
alias: DNS4ME – Zone 2 auf aktuelle IP setzen
mode: single
max_exceeded: silent
triggers:
  - trigger: state
    entity_id: binary_sensor.dns4me_DEIN_KONTO_ip_registriert
    to: "off"
  - trigger: homeassistant
    event: start
conditions:
  - condition: state
    entity_id: binary_sensor.dns4me_DEIN_KONTO_ip_registriert
    state: "off"
actions:
  - action: dns4me.set_zone_current_ip
    data:
      zone: "2"
```

**`dns4me.set_zone`** setzt Name und/oder Adresse (IP oder DynDNS-Hostname) einer Zone. Ein weggelassenes Feld bleibt unverändert, leerer Text löscht es.

```yaml
action: dns4me.set_zone
data:
  zone: "3"
  name: Eltern
  address: eltern.dyndns.org
```

Lehnt DNS4ME eine Adresse ab (z. B. „keine private Residential-IP“ oder „nicht auflösbar“), schlägt die Action mit genau dieser Meldung fehl.

### Attribute der Server-Sensoren

| Attribut | Bedeutung |
|---|---|
| `address` | IP-Adresse des Servers |
| `status` | `online` / `offline` / `unknown` (bei `unknown` ist der Sensor nicht verfügbar) |
| `type` | `dns` oder `proxy` |
| `last_check` | letzte Prüfung des Servers durch DNS4ME |
| `checked_at` | Zeitpunkt der Statusantwort |

### Hinweis

Die Integration nutzt die interne Web-API von dns4me.net (`/api/user/…`), die auch die Webseite verwendet. Es gibt dafür keine offizielle Dokumentation; ändert DNS4ME die API, kann die Integration brechen.

### Lizenz

[MIT](LICENSE)
