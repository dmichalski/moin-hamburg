# Changelog

What changed for you in each release. The Marketplace shows the same text when it offers an update.

From 1.0 on, the version numbers follow [Semantic Versioning](https://semver.org/): the options, the entity IDs
and the parts of the state key stay as they are until 2.0.

## 1.2.1 – 2026-12-15

Fixes from a full review of the code:

* **Clock changes.** Hold times and clocks now count real time: across the change to summer time a storm warning
  ended early and the snow and ice clocks started again, and in autumn a warning could stay for 90 instead of 30
  minutes. In the repeated hour of the autumn night the calendars were asked for a window running backwards, so for
  an hour no calendar day showed.
* **Wind.** Every moment counts by its own gust, or by its mean wind where the weather service gives no gust: a calm
  gust now no longer hides a storm forecast with mean wind only.
* **Ice drift** no longer starts from frost readings days apart when the temperature was missing in between.
* **Ships.** Odd values from Open Waters (negative or missing speeds, sources that are not text) no longer upset the
  request or the picture, and a ship that left the picture during an outage comes back with the next good answer.
* **Saved state.** The memory and the animation switch are written when the integration unloads, so a quick reload
  keeps them; gust and wind direction no longer fill the history database.

## 1.2.0 – 2026-12-09

**Readable buttons.** Since Home Assistant 2026.12, buttons and switches follow a theme's primary colour. The
Moin Hamburg accents are light, so the white text on filled buttons fell to 2.9:1 in some scenes. The themes now
write dark text on accent colours, the dark tone of the scene: at least 4.5:1 everywhere, as a new test checks
for all twelve scenes. Older parts of the frontend that put text on the accent colour get the same.

**Repairs lead to the integration.** From Home Assistant 2026.11 on, the notes "themes are not loaded" and "Open
Waters sends no ships" are linked to Moin Hamburg: they open the integration, hide while it is disabled and go
when it is removed. On 2026.9 and 2026.10 they appear as before.

## 1.1.0 – 2026-12-05

**Ships from Open Waters.** aisstream.io closes at the end of 2026 and no longer gives out keys. The ships now come
from [Open Waters](https://openwaters.io/ais/), free for personal use and without a key: switch them on in the
options. Every five minutes Moin Hamburg asks for the vessels in the harbour window, one request and no lasting
connection, and a ship lying at a terminal is there right after the start. The picture and the skyline sensor name
the AIS sources, as they ask. After several failed requests in a row a repair issue says so.

An aisstream.io key from 1.0 switches the ships on; it goes when the options are saved next. The key field and its
check are gone, nothing else changes.

## 1.0.0 – 2026-11-29

**Home matches.** Two new special days, by keyword in your calendars, while the match lasts: the floodlights of
the Millerntor for FC St. Pauli, just behind the Elbphilharmonie, and those of the Volksparkstadion for the HSV,
far off in the west. Fixture lists name the home side first, so the default keywords (`FC St. Pauli`,
`Hamburger SV`, `HSV`, ...) find the home matches only. A match beats the Dom and the school holidays.

**Hamburger Schnack.** A new option for German: "Moin" all day, "Schietwetter" for rain, "Waschküche" for fog,
"Kaiserwetter" for a clear day, and the wishes in Low German.

**Ships.** Optional, with a free key from aisstream.io: a cruise ship lying at a terminal and big container
ships under way, from live AIS reports. Moin Hamburg then keeps one connection to aisstream.io and sends only the
key and a window around the harbour. Without a key nothing changes, and no connection is made. The options turn a
key down only when aisstream.io clearly refuses it; if the feed then gets nothing for several attempts in a row, a
repair issue says so. The diagnostics show the state of the feed, never the key.

**Showcase page:** home matches and ships to try out; the page no longer mixes renderer files of two versions
from the browser cache.

## 0.3.0 – 2026-11-25

**Tide and storm surge.** A new optional field for the water level at the gauge Hamburg St. Pauli (Home
Assistant's own PEGELONLINE integration). The Elbe rises and falls in five steps from mean low to mean high tide
and bares a wet quay wall at low water. From 1.5 m above mean high tide the gauge brings the storm surge on its
own. Other gauges are refused: the tide marks are those of St. Pauli.

**Ice drift.** After four days of frost without a break, pack ice drifts down the Elbe and ice rims the quay; it
goes two days after the frost ends.

**Image entity.** `image.moin_hamburg_skyline`: the picture of the moment for picture cards, animated while the
switch is on, behind the login.

**Diagnostics** for bug reports, without calendar titles, names or image URLs.

Version 0.2.0 was never released; its changes are part of 0.3.0.

## 0.1.1 – 2026-11-22

An icon of its own: the skyline at dusk. Home Assistant shows it instead of "icon not available".

## 0.1.0 – 2026-11-22

First release: the drawn Hamburg skyline as dashboard background, following the weather, wind, season, moon,
warnings and Hamburg's special days; greeting and summary for the dashboard header; themes `moin-hamburg` and
`moin-hamburg-still`.
