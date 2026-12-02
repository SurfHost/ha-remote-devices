"""The Remote Devices integration.

A consumer integration for the Home Assistant 2026.4 `infrared` and 2026.5
`radio_frequency` entity platforms. Creates button, media_player, and fan
entities that send IR or RF commands via any available emitter
(e.g., Broadlink, ESPHome).

Built-in support: NEC, Sharp, and Denon protocol encoders for IR; raw
Broadlink-learned packet playback for both IR and RF.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .attach import async_release_owned_devices, async_resolve_attach_device
from .const import ATTACH_DEVICE, CONF_ATTACH_TO_DEVICE, DOMAIN

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BUTTON,
    Platform.FAN,
    Platform.MEDIA_PLAYER,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Remote Devices from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {}

    # Attach mode: the entities sit on a device of another integration, which
    # keeps that device. This entry is never added to it as an owner.
    if entry.data.get(CONF_ATTACH_TO_DEVICE):
        target = async_resolve_attach_device(hass, entry)
        if target is None:
            _LOGGER.error(
                "Target device %s of %s not found",
                entry.data[CONF_ATTACH_TO_DEVICE],
                entry.title,
            )
        else:
            if target.id != entry.data[CONF_ATTACH_TO_DEVICE]:
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_ATTACH_TO_DEVICE: target.id}
                )
            async_release_owned_devices(hass, entry, target)
            hass.data[DOMAIN][entry.entry_id][ATTACH_DEVICE] = target

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Remote Devices config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
