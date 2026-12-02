"""Attach mode: entities on a device of another integration, which keeps it."""

from __future__ import annotations

from typing import Any

import attr
import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.remote_devices.const import (
    CONF_ATTACH_TO_DEVICE,
    CONF_DEVICE_NAME,
    CONF_DEVICE_TYPE,
    CONF_EMITTER_ENTITY_ID,
    DEVICE_TYPE_NEC_TV,
    DOMAIN,
)

TV_IDENTIFIERS = {("webostv", "tv-123")}


@pytest.fixture
def tv(hass: HomeAssistant) -> tuple[MockConfigEntry, dr.DeviceEntry, er.RegistryEntry]:
    """A TV of another integration, with one entity of its own."""
    tv_entry = MockConfigEntry(domain="webostv", title="LG TV")
    tv_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=tv_entry.entry_id, identifiers=TV_IDENTIFIERS, name="LG TV"
    )
    tv_entity = er.async_get(hass).async_get_or_create(
        "media_player",
        "webostv",
        "tv-123",
        config_entry=tv_entry,
        device_id=device.id,
    )
    return tv_entry, device, tv_entity


def _attach_entry(hass: HomeAssistant, device_id: str) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="LG TV Buttons",
        data={
            CONF_EMITTER_ENTITY_ID: "infrared.blaster",
            CONF_DEVICE_TYPE: DEVICE_TYPE_NEC_TV,
            CONF_DEVICE_NAME: "LG TV",
            CONF_ATTACH_TO_DEVICE: device_id,
        },
    )
    entry.add_to_hass(hass)
    return entry


def _assert_attached(
    hass: HomeAssistant, entry: MockConfigEntry, tv_entry: MockConfigEntry, tv_id: str
) -> list[er.RegistryEntry]:
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get(tv_id)
    assert device is not None
    # The TV stays with its own integration, and this entry owns no device at all.
    assert device.config_entry_id == tv_entry.entry_id
    assert dr.async_entries_for_config_entry(dev_reg, entry.entry_id) == []
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert entities
    assert {e.device_id for e in entities} == {tv_id}
    return entities


def _assert_no_deprecation(caplog: pytest.LogCaptureFixture) -> None:
    assert "add_config_entry_id" not in caplog.text
    assert "single config entry" not in caplog.text
    assert "will stop working" not in caplog.text.lower()


async def test_attach_reload_and_remove(
    hass: HomeAssistant, tv: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """Attach, reload and remove leave the TV and its own entity alone."""
    tv_entry, tv_device, tv_entity = tv
    entry = _attach_entry(hass, tv_device.id)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    entities = _assert_attached(hass, entry, tv_entry, tv_device.id)
    assert hass.states.get(entities[0].entity_id) is not None

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert _assert_attached(hass, entry, tv_entry, tv_device.id) == entities

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    device = dev_reg.async_get(tv_device.id)
    assert device is not None
    assert device.config_entry_id == tv_entry.entry_id
    assert ent_reg.async_get(tv_entity.entity_id) is not None
    assert er.async_entries_for_config_entry(ent_reg, entry.entry_id) == []
    _assert_no_deprecation(caplog)


async def test_migrate_own_copy_of_the_tv(
    hass: HomeAssistant, tv: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """A copy of the TV owned by this entry goes, its entities move to the TV."""
    tv_entry, tv_device, tv_entity = tv
    entry = _attach_entry(hass, tv_device.id)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    # Older versions ended up with a device owned by this entry that carries the
    # TV's identifiers, with the buttons on it.
    copy = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers=TV_IDENTIFIERS, name="LG TV"
    )
    assert copy.id != tv_device.id
    old_button = ent_reg.async_get_or_create(
        "button",
        DOMAIN,
        f"{entry.entry_id}_power",
        config_entry=entry,
        device_id=copy.id,
        suggested_object_id="lg_tv_power_kept",
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert dev_reg.async_get(copy.id) is None
    _assert_attached(hass, entry, tv_entry, tv_device.id)
    kept = ent_reg.async_get(old_button.entity_id)
    assert kept is not None
    assert kept.device_id == tv_device.id
    assert ent_reg.async_get(tv_entity.entity_id) is not None
    _assert_no_deprecation(caplog)


async def test_migrate_split_composite_device(
    hass: HomeAssistant, tv: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """The stored id of a device split by HA 2026.8 resolves to the TV's split."""
    tv_entry, tv_device, _tv_entity = tv
    composite_id = "composite-tv-id"
    entry = _attach_entry(hass, composite_id)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    copy = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers=TV_IDENTIFIERS, name="LG TV"
    )
    # What the registry migration leaves behind: one device per config entry, both
    # remembering the id of the old shared device.
    for device in (tv_device, copy):
        current = dev_reg.async_get(device.id)
        assert isinstance(current, dr.DeviceEntry)
        dev_reg._devices[device.id] = attr.evolve(  # noqa: SLF001
            current, composite_device_id=composite_id
        )
    button = ent_reg.async_get_or_create(
        "button",
        DOMAIN,
        f"{entry.entry_id}_power",
        config_entry=entry,
        device_id=copy.id,
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.data[CONF_ATTACH_TO_DEVICE] == tv_device.id
    assert dev_reg.async_get(copy.id) is None
    _assert_attached(hass, entry, tv_entry, tv_device.id)
    moved = ent_reg.async_get(button.entity_id)
    assert moved is not None
    assert moved.device_id == tv_device.id
    _assert_no_deprecation(caplog)


async def test_missing_target_device(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture
) -> None:
    """A target device that is gone adds no entities and owns nothing."""
    entry = _attach_entry(hass, "does-not-exist")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id) == []
    assert "Target device does-not-exist" in caplog.text
