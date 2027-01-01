"""Decoder tests for the Cube T1 Pro action map.

These check the Zigbee2MQTT CTP-R01 formulas without Home Assistant installed.
"""

from __future__ import annotations

import unittest

from zhaquirks.xiaomi.aqara.cube_t1_pro import (
    ACTION_ANGLE,
    ACTION_FROM_SIDE,
    FLIP180,
    FLIP90,
    FLIP_TO_SIDE,
    HOLD,
    INACTIVITY,
    ROTATE_LEFT,
    ROTATE_RIGHT,
    SHAKE,
    SIDE,
    SIDE_UP,
    SLIDE,
    TAP,
    THROW,
    analog_action,
    battery_percentage_remaining,
    device_automation_triggers,
    multistate_action,
    side_up_action,
    voltage_attribute_to_volts,
)


class MultistateTests(unittest.TestCase):
    def test_named_codes(self) -> None:
        self.assertEqual(multistate_action(0)["action"], SHAKE)
        self.assertEqual(multistate_action(1)["action"], THROW)
        self.assertEqual(multistate_action(2)["action"], INACTIVITY)
        self.assertEqual(multistate_action(4)["action"], HOLD)

    def test_unknown_codes_match_z2m(self) -> None:
        for value in (3, 5, 63):
            self.assertIsNone(multistate_action(value))

    def test_faces(self) -> None:
        self.assertEqual(multistate_action(256), {"action": SLIDE, SIDE: 1, "value": 256})
        self.assertEqual(multistate_action(261), {"action": SLIDE, SIDE: 6, "value": 261})
        self.assertEqual(multistate_action(512), {"action": TAP, SIDE: 1, "value": 512})
        self.assertEqual(multistate_action(517), {"action": TAP, SIDE: 6, "value": 517})
        self.assertEqual(
            multistate_action(1024),
            {"action": FLIP_TO_SIDE, SIDE: 1, "value": 1024},
        )
        self.assertEqual(
            multistate_action(1029),
            {"action": FLIP_TO_SIDE, SIDE: 6, "value": 1029},
        )

    def test_flips(self) -> None:
        # 128 is a 180° flip onto face 1, which leaves face 6.
        self.assertEqual(
            multistate_action(128),
            {"action": FLIP180, SIDE: 1, ACTION_FROM_SIDE: 6, "value": 128},
        )
        self.assertEqual(
            multistate_action(133),
            {"action": FLIP180, SIDE: 6, ACTION_FROM_SIDE: 1, "value": 133},
        )
        # 64 is a 90° flip. side = (64 % 8) + 1, from = floor(0 / 8) + 1.
        self.assertEqual(
            multistate_action(64),
            {"action": FLIP90, SIDE: 1, ACTION_FROM_SIDE: 1, "value": 64},
        )
        # 73 = 64 + 8 + 1 -> side 2, from side 2.
        self.assertEqual(
            multistate_action(73),
            {"action": FLIP90, SIDE: 2, ACTION_FROM_SIDE: 2, "value": 73},
        )


class AnalogTests(unittest.TestCase):
    def test_direction_and_js_floor(self) -> None:
        left = analog_action(-1.239)
        self.assertEqual(left["action"], ROTATE_LEFT)
        self.assertEqual(left[ACTION_ANGLE], -1.24)
        right = analog_action(1.2)
        self.assertEqual(right["action"], ROTATE_RIGHT)
        self.assertEqual(right[ACTION_ANGLE], 1.2)
        # Zero is rotate_right, matching Math.floor and `value < 0`.
        zero = analog_action(0)
        self.assertEqual(zero["action"], ROTATE_RIGHT)
        self.assertEqual(zero[ACTION_ANGLE], 0)


class SideUpTests(unittest.TestCase):
    def test_zero_based_report(self) -> None:
        self.assertEqual(side_up_action(0), {"action": SIDE_UP, SIDE: 1, "value": 0})
        self.assertEqual(side_up_action(5), {"action": SIDE_UP, SIDE: 6, "value": 5})


class BatteryTests(unittest.TestCase):
    def test_z2m_window(self) -> None:
        # ZCL stores percent * 2. 2940 mV is 60% -> 120.
        self.assertEqual(battery_percentage_remaining(2850), 0)
        self.assertEqual(battery_percentage_remaining(3000), 200)
        self.assertEqual(battery_percentage_remaining(2925), 100)
        self.assertEqual(battery_percentage_remaining(2940), 120)
        self.assertEqual(battery_percentage_remaining(2000), 0)
        self.assertEqual(battery_percentage_remaining(4000), 200)

    def test_voltage_attribute_scale(self) -> None:
        self.assertEqual(voltage_attribute_to_volts(29.4), 2.94)
        self.assertIsNone(voltage_attribute_to_volts(None))


class TriggerTests(unittest.TestCase):
    def test_every_z2m_action_has_a_trigger(self) -> None:
        triggers = device_automation_triggers()
        commands = {spec["command"] for spec in triggers.values()}
        self.assertEqual(
            commands,
            {
                SHAKE,
                THROW,
                TAP,
                SLIDE,
                FLIP180,
                FLIP90,
                HOLD,
                SIDE_UP,
                ROTATE_LEFT,
                ROTATE_RIGHT,
                INACTIVITY,
                FLIP_TO_SIDE,
            },
        )
        self.assertEqual(triggers[(SLIDE, "face_4")]["args"][SIDE], 4)
        self.assertEqual(triggers[(FLIP90, "from_face_2")]["args"][ACTION_FROM_SIDE], 2)
        self.assertEqual(triggers[(FLIP90, "to_face_6")]["args"][SIDE], 6)


if __name__ == "__main__":
    unittest.main()
