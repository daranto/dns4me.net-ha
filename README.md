# DNS4ME für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)
[![GitHub Release](https://img.shields.io/github/v/release/daranto/dns4me.net-ha)](https://github.com/daranto/dns4me.net-ha/releases)
[![Validate](https://github.com/daranto/dns4me.net-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/daranto/dns4me.net-ha/actions/workflows/validate.yml)

Custom-Integration für Home Assistant, die dein [DNS4ME](https://dns4me.net)-Konto überwacht:
Serverstatus wie auf [dns4me.net/check](https://dns4me.net/check), Konto- und IP-Prüfung, ein Problem-Sensor,
Service-Actions für die IP-Zonen und eine eigene Dashboard-Karte.

Jeder ausgewählte Server wird ein Binärsensor (Geräteklasse *Konnektivität*): **Verbunden** = online, **Getrennt** = offline.

> Inoffizielles Projekt, nicht mit DNS4ME verbunden. Es nutzt die interne Web-API von dns4me.net (siehe [Hinweis](#hinweis)).

## Installation

### Über HACS (empfohlen)

[![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=daranto&repository=dns4me.net-ha&category=integration)

Oder von Hand:

1. In HACS oben rechts **⋮ → Benutzerdefinierte Repositories** öffnen.
2. Repository `https://github.com/daranto/dns4me.net-ha` eintragen, Typ **Integration**, **Hinzufügen**.
3. **DNS4ME** in HACS suchen, **Herunterladen**.
4. Home Assistant neu starten.

### Manuell

Den Ordner `custom_components/dns4me` aus dem [neuesten Release](https://github.com/daranto/dns4me.net-ha/releases/latest) nach `/config/custom_components/dns4me` kopieren und Home Assistant neu starten.

## Einrichtung

*Einstellungen → Geräte & Dienste → Integration hinzufügen → DNS4ME*

1. E-Mail-Adresse des dns4me-Kontos eingeben.
   - **Mit Authenticator-Schlüssel (empfohlen):** Hast du in dns4me eine Authenticator-App eingerichtet, trag deren Base32-Schlüssel ein. Home Assistant meldet sich dann bei abgelaufener Session selbst neu an.
   - **Ohne Schlüssel:** dns4me schickt einen 6-stelligen Code per E-Mail (oder fragt nach dem Code aus der App), den du im nächsten Schritt eingibst.
2. Die zu überwachenden Server auswählen, z. B. *HESSEN, DE (52.29.2.17)*.

Unter **Konfigurieren** lassen sich Serverauswahl und Abfrageintervall (Standard 300 s) ändern.

Läuft die Session ohne Authenticator-Schlüssel ab, meldet Home Assistant *Erneute Authentifizierung erforderlich*. Dort meldest du dich mit einem neuen Code an.

## Dashboard-Karte

Die Integration bringt die Karte **DNS4ME** (`custom:dns4me-card`) mit und meldet sie selbst im Frontend an. Du musst keine Ressource anlegen und nichts über HACS-Frontend installieren. Nach der Installation einmal die Browserseite neu laden.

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
- **Server:** online/offline/unbekannt als Zähler (offline-Namen per Tooltip), dazu die ausgewählten Server mit Status, Adresse und letzter Prüfung. Offline-Server stehen oben.
- **IP-Zonen:** alle drei Plätze mit Name und Adresse (bei DynDNS mit aufgelöster IP). Die Zone mit der aktuellen IP ist markiert, die anderen haben einen Knopf **Aktuelle IP setzen**. Steht in der Zone schon eine andere Adresse, fragt die Karte vorher nach.
- **Fuß:** Zeit der letzten Serverprüfung und **Check erneut ausführen**

Ein Klick auf eine Kachel, einen Zähler oder einen Server öffnet die Detailansicht mit Verlauf. Auf schmalen Bildschirmen stehen die Kacheln untereinander. Die Farben kommen aus deinem HA-Theme, die Sprache folgt der HA-Sprache (Deutsch/Englisch).

## Übersicht und Problem-Sensor

Am DNS4ME-Gerät gibt es außerdem die Werte der Check-Seite: *Konto aktiv*, *Bezahltes Konto*, *IP registriert*, *Öffentliche IP-Adresse*, *Server online/offline/unbekannt*, *Aktiv bis*, *Letzte Serverprüfung* und den Knopf *Check erneut ausführen*.

**Handlungsbedarf** (Geräteklasse *Problem*) ist an, sobald eines davon zutrifft:

- Konto nicht aktiv (`account_active`) oder nicht bezahlt (`paid`)
- öffentliche IP in keiner IP-Zone (`ip_registered`)
- einer der **ausgewählten** Server ist offline (`servers_offline`, Namen im Attribut `offline_servers`)

Server mit Status *unknown* und nicht ausgewählte Server zählen nicht. Die Kachel „DNS4ME DNS“ der Check-Seite fehlt bewusst: Sie prüft den DNS-Server des anfragenden Geräts, bei HA also nur den von Home Assistant selbst.

## Service-Actions für IP-Zonen

Die drei Zonen aus [IP access zones](https://dns4me.net/user-console/ip-access-zones) lassen sich per Nummer (`1`–`3` oder `Zone 3`) oder per Name ansprechen, auch wenn eine Zone keinen Namen hat. `config_entry_id` kann weggelassen werden, wenn nur ein Konto eingerichtet ist. Beide Actions liefern eine Antwort (`response_variable`) mit `zone_number`, alter und neuer Adresse und `changed`. Ist schon alles so eingestellt, schreiben sie nichts.

**`dns4me.set_zone_current_ip`**: trägt die aktuelle öffentliche IP von Home Assistant in die Zone ein, wie „Add current IP“ in der Konsole.

```yaml
automation:
  - alias: DNS4ME – neue Heim-IP eintragen
    triggers:
      - trigger: state
        entity_id: sensor.dns4me_DEIN_KONTO_offentliche_ip_adresse
    conditions:
      - condition: state
        entity_id: binary_sensor.dns4me_DEIN_KONTO_ip_registriert
        state: "off"
    actions:
      - action: dns4me.set_zone_current_ip
        data:
          zone: "1"
```

**`dns4me.set_zone`**: setzt Name und/oder Adresse (IP oder DynDNS-Hostname) einer Zone. Ein weggelassenes Feld bleibt unverändert, leerer Text löscht es.

```yaml
action: dns4me.set_zone
data:
  zone: "3"
  name: Papa
  address: papa.dyndns.org
```

Lehnt dns4me eine Adresse ab (z. B. „keine private Residential-IP“ oder „nicht auflösbar“), schlägt die Action mit genau dieser Meldung fehl.

## Attribute

| Attribut | Bedeutung |
|---|---|
| `address` | IP-Adresse des Servers |
| `status` | `online` / `offline` / `unknown` (bei `unknown` ist der Sensor nicht verfügbar) |
| `type` | `dns` oder `proxy` |
| `last_check` | letzte Prüfung des Servers durch dns4me |
| `checked_at` | Zeitpunkt der Statusantwort |

## Hinweis

Die Integration nutzt die interne Web-API von dns4me.net (`/api/user/server-status.json`), die auch die Check-Seite verwendet. Es gibt dafür keine offizielle Dokumentation; ändert dns4me die API, kann die Integration brechen.

## Lizenz

[MIT](LICENSE)
