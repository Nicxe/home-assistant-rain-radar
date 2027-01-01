# Automations and forecast quality

Choose the behaviour deliberately in Home Assistant's automation editor. Replace
example entity names with the entities belonging to your location. These recipes
are not installed automatically and do not replace existing automations.

## Notify once when a new rain episode starts

Use a state trigger on your **Rain soon** binary sensor, explicitly from `off` to
`on`. Require that the same entity has `is_stale` equal to `false` and
`window_complete` equal to `true`. A template condition in the editor can check
both attributes:

```jinja
{{ state_attr('binary_sensor.home_rain_soon', 'is_stale') == false
   and state_attr('binary_sensor.home_rain_soon', 'window_complete') == true }}
```

Add your chosen notification action. Use single execution mode. Repeated `on`
updates and `unavailable → on` do not create a new notification. A genuine
`off → on` starts another episode. This policy intentionally misses rain that
starts while the source is unavailable; it is a notification policy, not a
recovery policy or a persistent notification cooldown.

## Recover an action after a data interruption

For an action that must also run when valid rain data returns, use a state trigger
to `on` without a required previous state. Add the same freshness and completeness
condition. Also check the target's current state before acting: for example,
close a cover only when it is open. Use the normal idempotent close action and
single execution mode. Do not toggle a device.

With these conditions, `unavailable → on` can act when needed, but a cover already
closed is left alone. Whether this is appropriate for a particular cover depends
on its own controls and obstruction protection. This recipe does not promise a
new trigger if the entity was already `on` before the automation was enabled.
If startup reconciliation is required, add an explicit Home Assistant start
trigger and the same current-state and quality conditions, then test that path.

The two policies above are exercised through Home Assistant's automation engine
in `tests/test_automation_contracts.py`, using an isolated simulated action.
The tests include stale data, incomplete data, normal transitions, interruptions
and a target already in the desired state. They send no notifications and do
not operate real devices.

## Notify only on a confirmed numeric crossing

An entry reload can briefly make a risk value unavailable. For example, a
reading of 70% can return at 70% after the interruption. If your notification
requires a confirmed crossing, use a numeric state trigger **above 60** on
your rain risk sensor. Add this template condition in the automation editor.

```jinja
{{ trigger.from_state is not none
   and is_number(trigger.from_state.state)
   and trigger.from_state.attributes.get('is_stale') == false
   and trigger.from_state.attributes.get('window_complete') == true
   and trigger.to_state.attributes.get('is_stale') == false
   and trigger.to_state.attributes.get('window_complete') == true }}
```

The example requires a known previous value and fresh, complete forecasts
on both sides of the threshold. It suppresses the first high value after a
gap, even when risk really rose during the interruption. A new notification
requires a return to 60 or below followed by another rise above 60. Use this
only for notifications where missing that first warning is acceptable. The
condition depends on the numeric trigger's state objects. Test with actual
state transitions in a test instance instead of running the actions manually.

## Interpret values and status together

- A complete, known dry window can give `off`. Missing values give `unknown`;
  lost sources give `unavailable`. Never convert either to zero for a dry decision.
- DMI can retain cached estimates within its existing fallback lifetime. The card
  marks retained numbers as **Cached forecast**. Numeric states and their existing
  availability rules are preserved; automation conditions must reject stale data
  when freshness is required.
- Use the risk entity's own `window_complete`, `covered_from`, `covered_until`,
  `window_hours` and `is_stale`. The short-term sensor's completeness does not
  describe the full risk horizon. A positive partial maximum can be useful for a
  warning but cannot establish safety for the missing part.
- `probability_method: threshold` is DMI's precipitation threshold result, not a
  meteorological probability. The maximum interval probability from MET/SMHI is
  not the probability of at least one rain event anywhere in the entire window.
- `forecast_status.data_age_seconds` and `radar_status.data_age_seconds` refer to
  their respective sources. The aggregate data-age sensor uses the newest known
  source; it is not proof that both sources are fresh. Unknown model age stays
  unknown rather than being inferred from a successful download.
- A numeric trigger can re-arm across `unavailable`/`unknown`. To suppress recovery
  notifications, guard its previous state as well as current quality. To support
  recovery actions, check current need instead of assuming a new threshold crossing.

Existing entity IDs, numeric units, statistical metadata and Recorder history
are not migrated by this maintenance work. Changing forecast statistics or
excluding historical attributes requires a separate impact assessment.
