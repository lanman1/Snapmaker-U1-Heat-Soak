# Snapmaker U1 Heat Soak

**v0.4.1 (experimental).** Manual Klipper heat soak for ABS/ASA with the U1 cavity/curtain fan (`cavity_fan`). This version passed host-side template tests only; it has not been loaded into or run on a U1. A community member reported a successful manual soak and a failed print-wait attempt on an earlier version in [issue #1](https://github.com/lanman1/Snapmaker-U1-Heat-Soak/issues/1).

## Install and migrate

1. Back up the printer configuration, existing macro, and slicer profile. Remove `HEAT_SOAK_PRINT_GATE` from the slicer's Machine start G-code. Leave all stock print-start and heater safeguards intact. Do not update while a print or heat soak is active.
2. If your U1 firmware permits a custom Klipper include, replace the existing `heat_soak.cfg` and reload Klipper. Keep a single `[include heat_soak.cfg]`. The macro expects `[fan_generic cavity_fan]`, `[temperature_sensor cavity]`, an idle timeout, `[virtual_sdcard]`/print status, `[pause_resume]` for pause status, and `[respond]`.
3. Test while present at the printer. Start the soak manually, wait for successful completion, then submit the print normally. If upgrading from v0.4.0, clear any existing held job using the normal U1 controls before reloading.

## Commands

```gcode
# Timed mode: warm the bed, then soak for 20 minutes
HEAT_SOAK BED=100 MINUTES=20 MAX_TIME=60 FAN=0.4

# Chamber mode: wait at or above 40 C for 10 minutes after the bed warms
HEAT_SOAK BED=100 CHAMBER=40 STABILIZE=10 MAX_TIME=60 FAN=0.4

HEAT_SOAK_STATUS
CANCEL_HEAT_SOAK
CANCEL_HEAT_SOAK KEEP_BED=1
```

- `CHAMBER=0` selects timed mode. A chamber target of 20–50 °C selects chamber mode. `STABILIZE=0` accepts the first at-target sample after the bed reaches its target tolerance. In chamber mode, a below-target sample resets the stabilization countdown.
- `MAX_TIME` includes warmup. It must exceed the selected timed or stabilization period; allow additional time for warmup. A separate one-shot Klipper timer ends the soak even if the monitor stops polling, provided the host is responsive and can execute commands. It is **not** a hardware watchdog. The displayed soak/stabilization time is approximate.
- At successful completion the cavity fan stops and the bed stays at its target until a new printer command or idle shutdown. To turn it off after completion, use the normal printer controls. `CANCEL_HEAT_SOAK` acts only during an active soak.
- A bed setpoint change ends the soak without undoing the new setpoint. If a print is detected before completion, the macro stops managing the soak without issuing heater, fan, or idle-timeout commands during that print. Normal idle soak exits restore the configured timeout, not any earlier runtime override. If a print interrupted a soak, verify the idle timeout and fan state after the job; a normal Klipper restart while idle restores the configured timeout.
- The legacy gate command is a no-op when no soak is active and reports an error when a soak is active. It does not implement a hold or guarantee that OEM start commands have not already run. There is **no** automatic pause, resume, or job queue. `HEAT_SOAK_CLEAR` is retained as a harmless compatibility command.

## Supervised U1 checks before release

1. With no print active, try `HEAT_SOAK BED=60 MINUTES=1 MAX_TIME=5 FAN=0.2`. Check the status during warmup and soak. Confirm completion leaves the bed at target, stops the cavity fan, and restores idle timeout. Then turn off the bed normally.
2. Cancel a new soak while warmup is in progress. Confirm the bed target and fan go to zero and the idle timeout returns to its configured value. Repeat with `KEEP_BED=1`, then turn off the bed normally.
3. Supervise a modest chamber target and verify the stabilization countdown resets if temperature goes below target. Do not alter or bypass printer safeguards to force a temperature change.
4. Confirm expiry leaves the bed off and the macro idle when no print is active and the macro still owns the bed target. Use a conservative supervised test with a chamber target the printer does not reach during the allotted period; end early if anything is unexpected.
5. After a completed soak, start a normal print with stock start G-code and no gate. Confirm the normal U1 print and cancel controls still work. Record the U1 firmware and slicer versions used.

## Host-only regression tests

Install Python 3 and Jinja2, then run `python3 tests/test_heat_soak.py`. The tests render the macro templates and exercise their command output against mocked printer state. They do not validate Snapmaker's exact firmware, timer scheduling, actual sensors/heaters, or OEM G-code behavior.

## Upstream

- [Klipper delayed G-code and macro templating](https://www.klipper3d.org/Command_Templates.html)
- [Snapmaker U1 firmware configuration](https://github.com/Snapmaker/u1-klipper/blob/main/lava/printer.cfg)
- [Snapmaker print-start handlers](https://github.com/Snapmaker/u1-klipper/blob/main/klippy/extras/virtual_sdcard.py#L310-L395)

## License

[GNU GPL v3.0](LICENSE). Community project, not endorsed by Snapmaker.
