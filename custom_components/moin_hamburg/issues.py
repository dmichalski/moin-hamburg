"""Repair issues of Moin Hamburg, linked to its config entry where Home Assistant can.

From Home Assistant 2026.11 on an issue can name its config entry: the repair then leads straight to the
integration, hides while it is disabled and goes when it is removed. The integration still runs on 2026.9 and
2026.10, whose async_create_issue lacks the parameter, so it is passed only where it exists.
"""
from __future__ import annotations

import inspect

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN

LINKS_ENTRIES = 'config_entry_id' in inspect.signature(ir.async_create_issue).parameters


@callback
def async_raise(hass: HomeAssistant, issue_id: str, entry_id: str | None) -> None:
    """Create the warning issue_id (its translation key too), linked to the entry if possible."""
    link = {'config_entry_id': entry_id} if LINKS_ENTRIES and entry_id else {}
    ir.async_create_issue(hass, DOMAIN, issue_id, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key=issue_id, **link)


@callback
def async_clear(hass: HomeAssistant, issue_id: str) -> None:
    ir.async_delete_issue(hass, DOMAIN, issue_id)
