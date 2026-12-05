# Security

## Reporting a vulnerability

Please report it privately: *Security → Report a vulnerability* on this
repository. Please don't open a public issue for it. You will get an answer
within a week.

Only the latest release gets fixes.

## What the integration does

* It has no dependencies beyond Home Assistant. It reads the weather, the sun,
  the warning sensors, calendars and the water level sensor you choose, and
  nothing else.
* With the ships off it makes no network connections. With them on, it asks
  `ais.openwaters.io` every five minutes for the vessels in a fixed window
  around the Hamburg harbour, naming itself in the User-Agent; nothing about
  your home is sent, and no key is needed. An aisstream.io key left from
  version 1.0 stays in the options until they are saved again; the
  diagnostics leave it out.
* It writes into the configuration folder:
  * images to `www/moin_hamburg/`
  * the themes to `themes/moin-hamburg.yaml`
  * its memory to `.storage/moin_hamburg.memory`

  Removing the integration deletes all three.
* Home Assistant serves the images at `/moin_hamburg/` without a login, like
  everything below `www/`. The file names come from a random secret of each
  installation, not from the state key, so nobody can probe which picture is
  showing (a birthday, the school holidays).
* Names from birthday events appear in the greeting, never in the picture.
* `image.moin_hamburg_skyline` serves the same picture through Home
  Assistant's image proxy, which needs a login.
