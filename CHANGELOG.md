# Changelog

## v0.5.0-dev — 2026-12-15

- Automatic OEM Top Cover detection and recirculation preference.
- FAN_MODE=AUTO/OEM/CAVITY/BOTH/OFF; independent OEM_FAN speed.
- Runtime cover-disconnect handling and firmware-compatibility documentation.
- Preserve nonblocking cancellation and no automatic print resume.
- Experimental: U1 hardware validation pending.

## v0.4.1 (experimental)

- Arm a separate one-shot Klipper timer before applying heat; keep native firmware heater protections.
- Check required printer objects and reject invalid or insufficient time settings before changing printer state.
- On cancel/timeout paths that turn off the bed, issue heater-off before fan cleanup.
- Show named phases, approximate soak/stabilization time, and the last outcome in `HEAT_SOAK_STATUS`.
- Remove automatic pause/resume. Keep the old command names for compatibility; remove the gate line from slicer start G-code and submit prints manually after the soak.
- Add host-only regression tests and supervised U1 acceptance checks. No v0.4.1 hardware validation yet.

## v0.4.0 — 2026-10-11

- Add optional chamber target (`CHAMBER`) and continuous stabilization period (`STABILIZE`).
- Add overall `MAX_TIME` limit including warmup.
- Add `HEAT_SOAK_PRINT_GATE` experimental print-start PAUSE/RESUME integration.
- Print gate holds submitted print after cancellation or timeout; never auto-releases failed soaks.
- Add `HEAT_SOAK_CLEAR` gate recovery command and expanded status reporting.
- Preserve cancel behavior, cavity fan control, and changed-bed-target detection.
- Update comprehensive installation, Snapmaker Orca start-code, and validation instructions.

**Hardware verification: pending. Pause/resume start-code behavior requires testing.**

## v0.3.0 — 2026-10-10

- Nonblocking delayed G-code heat-soak polling; cancel/status commands.

## v0.2.0 — 2026-10-10

- Switch to cavity/curtain fan control (`cavity_fan`).

## v0.1.0 — 2026-10-10

- Initial experimental timed soak using Top Cover purifier.
