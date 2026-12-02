"""Put the entities of an attach entry on a device of another integration.

The target device stays with its own integration. The entities only point at it,
through Entity.device_entry, as Home Assistant's own helpers such as template and
switch_as_x do. This config entry never becomes an owner of the device.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import CONF_ATTACH_TO_DEVICE

_LOGGER = logging.getLogger(__name__)


@callback
def async_resolve_attach_device(
    hass: HomeAssistant, entry: ConfigEntry
) -> dr.DeviceEntry | None:
    """Return the device of another integration this entry attaches to.

    Up to 0.15, setup added this config entry to the target device. Since Home
    Assistant 2026.8 a device has one config entry, so the registry split such a
    device into one copy per config entry, each remembering the old id as
    composite_device_id. The stored id may therefore be that old id, or point at
    the copy owned by this entry; either way the copy of the other integration
    is the real target.
    """
    device_id: str | None = entry.data.get(CONF_ATTACH_TO_DEVICE)
    if not device_id:
        return None
    dev_reg = dr.async_get(hass)
    composite_id = device_id
    if not dev_reg.async_get_devices_for_composite_device_id(device_id):
        device = dev_reg.async_get(device_id)
        if device is None or not isinstance(device, dr.DeviceEntry):
            return None
        if device.config_entry_id != entry.entry_id:
            return device
        if device.composite_device_id is None:
            return None
        composite_id = device.composite_device_id
    for split in dev_reg.async_get_devices_for_composite_device_id(composite_id):
        if split.config_entry_id != entry.entry_id:
            return split
    return None


@callback
def async_release_owned_devices(
    hass: HomeAssistant, entry: ConfigEntry, target: dr.DeviceEntry
) -> None:
    """Remove the devices this attach entry owns, keeping their entities.

    An attach entry has no device of its own. Any device it owns is a leftover:
    its copy of a split target device, a duplicate created from the target's
    identifiers, or its own device from before a switch to attach mode. The
    entities on it move to the target first, because removing a device also
    removes its entities.
    """
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if device.id == target.id:
            continue
        for entity in er.async_entries_for_device(
            ent_reg, device.id, include_disabled_entities=True
        ):
            ent_reg.async_update_entity(entity.entity_id, device_id=target.id)
        _LOGGER.debug(
            "Removing device %s owned by %s; its entities now sit on %s",
            device.id,
            entry.title,
            target.id,
        )
        dev_reg.async_remove_device(device.id)
