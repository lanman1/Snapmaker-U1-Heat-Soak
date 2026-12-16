"""Host-only regression tests. Does not connect to Klipper or a printer."""
import ast
import configparser
import shlex
import unittest
from pathlib import Path

from jinja2 import Environment, StrictUndefined

CFG = Path(__file__).resolve().parents[1] / "heat_soak.cfg"
ENV = Environment(variable_start_string="{", variable_end_string="}",
                  undefined=StrictUndefined)


def raise_error(message):
    raise ValueError(message)


class MockPrinter:
    def __init__(self):
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(CFG, encoding="utf-8")
        self.templates = {key.split(" ", 1)[1]: ENV.from_string(cfg[key]["gcode"])
                          for key in cfg.sections()}
        self.state = {key.removeprefix("variable_"): ast.literal_eval(val)
                      for key, val in cfg["gcode_macro _HEAT_SOAK_STATE"].items()
                      if key.startswith("variable_")}
        self.printer = {
            "gcode_macro _HEAT_SOAK_STATE": self.state,
            "heater_bed": {"temperature": 25.0, "target": 0.0},
            "temperature_sensor cavity": {"temperature": 25.0},
            "fan_generic cavity_fan": {"speed": 0.0},
            "idle_timeout": {},
            "configfile": {"settings": {"idle_timeout": {"timeout": 300.0}}},
            "print_stats": {"state": "standby"},
            "pause_resume": {"is_paused": False},
        }
        self.timers = {}
        self.trace = []
        self.idle_timeout = 300.0
        self.fail_fan = False
        self.purifier_on = False
        self.purifier_mode = 0
        self.bed = self.printer["heater_bed"]
        self.cavity = self.printer["temperature_sensor cavity"]

    def run(self, name, **params):
        script = self.templates[name].render(printer=self.printer, params=params,
                                             action_raise_error=raise_error)
        for raw in script.splitlines():
            raw = raw.strip()
            if not raw or raw.startswith("#"):
                continue
            self.trace.append(raw)
            command, *tokens = shlex.split(raw)
            args = dict(token.split("=", 1) for token in tokens if "=" in token)
            if command == "SET_GCODE_VARIABLE":
                self.state[args["VARIABLE"]] = ast.literal_eval(args["VALUE"])
            elif command == "UPDATE_DELAYED_GCODE":
                self.timers[args["ID"]] = float(args["DURATION"])
            elif command == "SET_IDLE_TIMEOUT":
                self.idle_timeout = float(args["TIMEOUT"])
            elif command == "SET_FAN_SPEED":
                if self.fail_fan:
                    raise RuntimeError("mock fan command failed")
                self.printer["fan_generic cavity_fan"]["speed"] = float(args["SPEED"])
            elif command == "SET_PURIFIER_MODE":
                self.purifier_mode = int(args["MODE"])
                self.printer["purifier"]["mode"] = self.purifier_mode
            elif command == "M140":
                self.bed["target"] = float(tokens[0][1:])
            elif command in ("_HEAT_SOAK_FINISH", "_HEAT_SOAK_FANS_START", "_HEAT_SOAK_FANS_STOP", "_HEAT_SOAK_FAN_FALLBACK"):
                self.run(command, **args)
            elif command != "RESPOND":
                raise AssertionError(f"Unexpected command: {command}")

    def fire(self, timer):
        assert self.timers.get(timer, 0) > 0, timer
        self.timers[timer] = 0
        self.run(timer)

    def tick(self):
        self.fire("_HEAT_SOAK_TICK")

    def start(self, **params):
        self.run("HEAT_SOAK", BED="60", **params)


class HeatSoakTests(unittest.TestCase):
    def setUp(self):
        self.p = MockPrinter()

    def test_default_path_arms_deadline_before_heating(self):
        p = self.p
        p.start()
        self.assertEqual(p.timers["_HEAT_SOAK_DEADLINE"], 3600)
        self.assertLess(next(i for i, c in enumerate(p.trace) if "_DEADLINE DURATION=3600" in c),
                        p.trace.index("M140 S60.0"))
        self.assertNotIn("RESUME", CFG.read_text().splitlines())

    def test_timed_completion_keeps_bed_and_restores_idle(self):
        p = self.p
        p.start(MINUTES="1", MAX_TIME="2")
        p.tick()
        self.assertEqual(p.state["phase"], 1)
        self.assertEqual(p.state["ticks_left"], 30)
        p.bed["temperature"] = 60
        p.tick()
        for _ in range(29):
            p.tick()
        self.assertEqual(p.state["ticks_left"], 1)
        p.tick()
        self.assertEqual(p.state["last_reason"], "completed")
        self.assertEqual(p.timers, {"_HEAT_SOAK_DEADLINE": 0, "_HEAT_SOAK_TICK": 0})
        self.assertEqual(p.bed["target"], 60)
        self.assertEqual(p.printer["fan_generic cavity_fan"]["speed"], 0)
        self.assertEqual(p.idle_timeout, 300)
        p.run("CANCEL_HEAT_SOAK")
        self.assertEqual(p.bed["target"], 60)

    def test_chamber_dip_restarts_stabilization(self):
        p = self.p
        p.start(CHAMBER="35", STABILIZE="1", MAX_TIME="5")
        p.bed["temperature"] = 60
        p.cavity["temperature"] = 36
        p.tick()
        p.tick()
        self.assertEqual(p.state["ticks_left"], 29)
        p.cavity["temperature"] = 34
        p.tick()
        self.assertEqual(p.state["ticks_left"], 30)
        p.cavity["temperature"] = 36
        for _ in range(30):
            p.tick()
        self.assertEqual(p.state["last_reason"], "completed")

    def test_zero_stabilization_waits_for_chamber_target(self):
        p = self.p
        p.start(CHAMBER="35", STABILIZE="0", MAX_TIME="5")
        p.bed["temperature"] = 60
        p.tick()
        p.tick()
        self.assertTrue(p.state["active"])
        p.cavity["temperature"] = 35
        p.tick()
        self.assertEqual(p.state["last_reason"], "completed")

    def test_deadline_without_any_monitor_ticks_turns_off_bed(self):
        p = self.p
        p.start()
        p.fire("_HEAT_SOAK_DEADLINE")
        self.assertEqual(p.bed["target"], 0)
        self.assertEqual(p.state["last_reason"], "timed_out")
        self.assertEqual(p.idle_timeout, 300)

    def test_heater_off_precedes_failing_fan_cleanup(self):
        p = self.p
        p.start()
        p.fail_fan = True
        with self.assertRaises(RuntimeError):
            p.run("CANCEL_HEAT_SOAK")
        self.assertEqual(p.bed["target"], 0)
        self.assertEqual(p.idle_timeout, 300)
        self.assertFalse(p.state["active"])

    def test_failed_fan_start_leaves_deadline_armed(self):
        p = self.p
        p.fail_fan = True
        with self.assertRaises(RuntimeError):
            p.start()
        self.assertEqual(p.bed["target"], 0)
        self.assertGreater(p.timers["_HEAT_SOAK_DEADLINE"], 0)
        with self.assertRaises(RuntimeError):
            p.fire("_HEAT_SOAK_DEADLINE")
        self.assertFalse(p.state["active"])
        self.assertEqual(p.idle_timeout, 300)

    def test_cancel_keep_bed_and_user_target_change(self):
        p = self.p
        p.start()
        p.run("CANCEL_HEAT_SOAK", KEEP_BED="1")
        self.assertEqual(p.bed["target"], 60)
        p.start()
        p.bed["target"] = 55
        p.tick()
        self.assertEqual(p.bed["target"], 55)
        self.assertEqual(p.state["last_reason"], "bed_target_changed")

    def test_invalid_inputs_and_missing_components_leave_printer_untouched(self):
        p = self.p
        for kwargs in ({"MINUTES":"30", "MAX_TIME":"20"}, {"MINUTES":"1.2"},
                       {"FAN":"nan"}, {"CHAMBER":"oops"}, {"DURATION":"10"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                p.start(**kwargs)
        p.printer.pop("fan_generic cavity_fan")
        with self.assertRaises(ValueError):
            p.start()
        self.assertFalse(p.trace)

    def test_print_takeover_does_not_change_heater_fan_or_idle(self):
        for state in ("printing", "paused"):
            for event in ("tick", "deadline", "cancel"):
                with self.subTest(state=state, event=event):
                    p = MockPrinter()
                    p.start()
                    p.printer["print_stats"]["state"] = state
                    if event == "tick":
                        p.tick()
                    elif event == "deadline":
                        p.fire("_HEAT_SOAK_DEADLINE")
                    else:
                        p.run("CANCEL_HEAT_SOAK")
                    self.assertEqual(p.bed["target"], 60)
                    self.assertEqual(p.printer["fan_generic cavity_fan"]["speed"], 0.4)
                    self.assertEqual(p.state["last_reason"], "print_started")

    def test_legacy_gate_inactive_is_noop_and_active_fails_with_no_pause(self):
        p = self.p
        p.run("HEAT_SOAK_PRINT_GATE")
        self.assertFalse(p.trace)
        p.start()
        before = list(p.trace)
        with self.assertRaises(ValueError):
            p.run("HEAT_SOAK_PRINT_GATE")
        self.assertEqual(p.trace, before)

    def test_status_renders_named_phases_and_remaining_time(self):
        p = self.p
        p.run("HEAT_SOAK_STATUS")
        self.assertIn("Heat soak idle", p.trace[-1])
        p.start(MINUTES="1", MAX_TIME="2")
        p.run("HEAT_SOAK_STATUS")
        self.assertIn("warming bed", p.trace[-1])
        p.bed["temperature"] = 60
        p.tick()
        p.run("HEAT_SOAK_STATUS")
        self.assertIn("timed soak", p.trace[-1])
        self.assertIn("~60 s", p.trace[-1])

    def test_auto_prefers_oem_when_detected(self):
        p = self.p
        p.printer["purifier"] = {"power_detected": True, "inner_fan": {"speed": 0}, "mode": 0}
        p.start()
        self.assertEqual(p.state["effective_mode"], "OEM")
        self.assertEqual(p.purifier_mode, 3)
        self.assertEqual(p.printer["fan_generic cavity_fan"]["speed"], 0)
        p.run("CANCEL_HEAT_SOAK")
        self.assertEqual(p.purifier_mode, 0)

    def test_explicit_oem_without_cover_rejected(self):
        with self.assertRaises(ValueError):
            self.p.start(FAN_MODE="OEM")
        self.assertEqual(self.p.trace, [])

    def test_both_uses_both_fans(self):
        p = self.p
        p.printer["purifier"] = {"power_detected": True, "inner_fan": {"speed": 0}, "mode": 0}
        p.start(FAN_MODE="BOTH", FAN="0.3", OEM_FAN="0.6")
        self.assertEqual(p.state["effective_mode"], "BOTH")
        self.assertEqual(p.printer["fan_generic cavity_fan"]["speed"], 0.3)
        self.assertEqual(p.purifier_mode, 3)
        p.run("CANCEL_HEAT_SOAK")
        self.assertEqual(p.printer["fan_generic cavity_fan"]["speed"], 0)
        self.assertEqual(p.purifier_mode, 0)

    def test_auto_disconnect_fallback_and_stabilization_reset(self):
        p = self.p
        p.printer["purifier"] = {"power_detected": True, "inner_fan": {"speed": 0}, "mode": 0}
        p.start(CHAMBER="35", STABILIZE="2", MAX_TIME="15")
        p.bed["temperature"] = 60
        p.tick()
        p.cavity["temperature"] = 36
        p.tick()
        self.assertEqual(p.state["ticks_left"], 59)
        p.printer["purifier"]["power_detected"] = False
        p.tick()
        self.assertEqual(p.state["effective_mode"], "CAVITY")
        self.assertEqual(p.state["ticks_left"], 60)
        self.assertEqual(p.printer["fan_generic cavity_fan"]["speed"], 0.4)

    def test_explicit_oem_disconnect_aborts(self):
        p = self.p
        p.printer["purifier"] = {"power_detected": True, "inner_fan": {"speed": 0}, "mode": 0}
        p.start(FAN_MODE="OEM")
        p.printer["purifier"]["power_detected"] = False
        p.tick()
        self.assertEqual(p.state["last_reason"], "cover_disconnected")
        self.assertEqual(p.bed["target"], 0)

    def test_off_does_not_change_fans(self):
        p = self.p
        p.start(FAN_MODE="OFF")
        self.assertEqual(p.state["effective_mode"], "OFF")
        self.assertFalse(any(x.startswith("SET_FAN_SPEED") or x.startswith("SET_PURIFIER_MODE") for x in p.trace))
        p.run("CANCEL_HEAT_SOAK")
        self.assertFalse(any(x.startswith("SET_FAN_SPEED") or x.startswith("SET_PURIFIER_MODE") for x in p.trace))


if __name__ == "__main__":
    unittest.main(verbosity=2)
