"""Exercise documented automation policies through Home Assistant's engine."""

from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant.common import async_mock_service


@pytest.mark.parametrize("recover", [False, True])
async def test_notification_and_recovery_policies(hass, recover):
    """Unknown and stale data do not act; recovery is explicitly opt-in."""
    calls = async_mock_service(hass, "audit_test", "record")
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
    hass.states.async_set("cover.audit_test", "closed")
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


@pytest.mark.parametrize("gap", ["unavailable", "unknown"])
async def test_numeric_notification_requires_known_crossing(hass, gap):
    """Replay a reload and require two valid samples for a new notification."""
    entity = "sensor.audit_risk"
    quality = {"is_stale": False, "window_complete": True}
    calls = async_mock_service(hass, "audit_test", "record")
    hass.states.async_set(entity, "60", quality)
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "alias": "Rain risk crossing",
                    "triggers": [
                        {"trigger": "numeric_state", "entity_id": entity, "above": 60}
                    ],
                    "conditions": [
                        {
                            "condition": "template",
                            "value_template": (
                                "{{ trigger.from_state is not none "
                                "and is_number(trigger.from_state.state) "
                                "and trigger.from_state.attributes.get('is_stale') == false "
                                "and trigger.from_state.attributes.get('window_complete') == true "
                                "and trigger.to_state.attributes.get('is_stale') == false "
                                "and trigger.to_state.attributes.get('window_complete') == true }}"
                            ),
                        }
                    ],
                    "actions": [
                        {
                            "action": "audit_test.record",
                            "data": {"risk": "{{ trigger.to_state.state | int }}"},
                        }
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()

    async def transition(value, attributes=quality):
        hass.states.async_set(entity, value, attributes)
        await hass.async_block_till_done()

    await transition("70")
    assert [call.data["risk"] for call in calls] == [70]
    await transition(gap, {})
    await transition("70")
    await transition("60")
    await transition(gap, {})
    await transition("80")
    for flag in ("is_stale", "window_complete"):
        invalid = {**quality, flag: not quality[flag]}
        await transition("50", invalid)
        await transition("75")
        await transition("50")
        await transition("75", invalid)
        await transition("76")
    assert [call.data["risk"] for call in calls] == [70]
    await transition("60")
    await transition("61")
    assert [call.data["risk"] for call in calls] == [70, 61]
