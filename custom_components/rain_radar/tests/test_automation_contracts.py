"""Exercise documented automation policies through Home Assistant's engine."""

from homeassistant.setup import async_setup_component
import pytest


@pytest.mark.parametrize("recover", [False, True])
async def test_notification_and_recovery_policies(hass, recover):
    """Unknown and stale data do not act; recovery is explicitly opt-in."""
    calls = []

    async def record(call):
        calls.append(call)
        hass.states.async_set("cover.audit_test", "closed")

    hass.services.async_register("audit_test", "record", record)
    quality = {"is_stale": False, "window_complete": True}
    hass.states.async_set("binary_sensor.audit_rain", "off", quality)
    hass.states.async_set("cover.audit_test", "open")
    trigger = {"platform": "state", "entity_id": "binary_sensor.audit_rain", "to": "on"}
    if not recover:
        trigger["from"] = "off"
    conditions = [
        {
            "condition": "template",
            "value_template": "{{ state_attr('binary_sensor.audit_rain', 'is_stale') == false and state_attr('binary_sensor.audit_rain', 'window_complete') == true }}",
        }
    ]
    if recover:
        conditions.append(
            {"condition": "state", "entity_id": "cover.audit_test", "state": "open"}
        )
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "alias": "Rain audit policy",
                    "trigger": trigger,
                    "condition": conditions,
                    "action": {"service": "audit_test.record"},
                    "mode": "single",
                }
            ]
        },
    )
    await hass.async_block_till_done()

    async def transition(value, attributes=quality):
        hass.states.async_set("binary_sensor.audit_rain", value, attributes)
        await hass.async_block_till_done()

    await transition("on", {**quality, "is_stale": True})
    assert len(calls) == 0
    await transition("off")
    await transition("on")
    assert len(calls) == 1
    await transition("unavailable")
    await transition("on")
    assert (
        len(calls) == 1
    )  # notification suppressed; already-closed action is idempotent
    hass.states.async_set("cover.audit_test", "open")
    await transition("unavailable")
    await transition("on")
    assert len(calls) == (2 if recover else 1)
    await transition("unknown")
    await transition("off")
    await transition("on", {**quality, "window_complete": False})
    assert len(calls) == (2 if recover else 1)
