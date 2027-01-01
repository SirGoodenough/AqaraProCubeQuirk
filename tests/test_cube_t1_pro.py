"""Tests for the Aqara Cube T1 Pro quirk.

These run inside zigpy/zha-device-handlers, where ``zigpy_device_from_v2_quirk``
and the Xiaomi heartbeat parser are available. Copy
``zhaquirks/xiaomi/aqara/cube_t1_pro.py`` into that tree before running them.
"""

from __future__ import annotations

from unittest import mock

import zigpy.types as t
from zigpy.zcl import Cluster, ClusterType
from zigpy.zcl.clusters.general import AnalogInput, MultistateInput, PowerConfiguration
from zigpy.zcl.foundation import (
    DataTypeId,
    Status,
    TypeValue,
    WriteAttributesStatusRecord,
)

from tests.common import wait_for_zigpy_tasks
from zhaquirks.xiaomi.aqara import cube_aqgl01, cube_t1_pro
from zhaquirks.xiaomi.aqara.cube_t1_pro import (
    ACTION_ANGLE,
    ACTION_FROM_SIDE,
    FLIP90,
    FLIP180,
    FLIP_TO_SIDE,
    HOLD,
    INACTIVITY,
    OP_MODE_ATTR,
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

XIAOMI_AQARA_ATTRIBUTE = 0x00F7


def _aqara_report(
    items: list[tuple[int, DataTypeId, t.FixedIntType | t.FloatingType]],
) -> bytes:
    """Serialize an Aqara 0x00F7 payload of (tag, type, value) entries."""

    payload = b""
    for tag, data_type, value in items:
        payload += bytes([tag]) + TypeValue(data_type, value).serialize()
    return payload


def _cube(zigpy_device_from_v2_quirk):
    """Build a T1 Pro with the clusters the real cube reports."""

    return zigpy_device_from_v2_quirk(
        "LUMI",
        "lumi.remote.cagl02",
        endpoint_ids=[1, 2, 3],
        cluster_ids={
            1: {
                PowerConfiguration.cluster_id: ClusterType.Server,
                MultistateInput.cluster_id: ClusterType.Server,
            },
            2: {MultistateInput.cluster_id: ClusterType.Server},
            3: {AnalogInput.cluster_id: ClusterType.Server},
        },
    )


def test_multistate_matches_zigbee2mqtt() -> None:
    """The action numbers are the CTP-R01 map, including the codes Z2M ignores."""

    assert multistate_action(0)["action"] == SHAKE
    assert multistate_action(1)["action"] == THROW
    assert multistate_action(2)["action"] == INACTIVITY
    assert multistate_action(4)["action"] == HOLD
    # The old cube uses 3 for drop. This cube has no such action.
    assert multistate_action(3) is None
    assert multistate_action(63) is None

    assert multistate_action(256)[SIDE] == 1
    assert multistate_action(261)["action"] == SLIDE
    assert multistate_action(261)[SIDE] == 6
    assert multistate_action(512)["action"] == TAP
    assert multistate_action(517)[SIDE] == 6
    assert multistate_action(1024)["action"] == FLIP_TO_SIDE
    assert multistate_action(1029)[SIDE] == 6

    flip180 = multistate_action(128)
    assert flip180["action"] == FLIP180
    assert flip180[SIDE] == 1
    assert flip180[ACTION_FROM_SIDE] == 6
    opposite = multistate_action(133)
    assert opposite[SIDE] == 6
    assert opposite[ACTION_FROM_SIDE] == 1

    flip90 = multistate_action(64)
    assert flip90["action"] == FLIP90
    assert flip90[SIDE] == 1
    assert flip90[ACTION_FROM_SIDE] == 1
    turned = multistate_action(73)
    assert turned[SIDE] == 2
    assert turned[ACTION_FROM_SIDE] == 2


def test_analog_rotation_uses_javascript_floor() -> None:
    """Negative rotation is left, and the angle is floored toward -infinity."""

    left = analog_action(-1.239)
    assert left["action"] == ROTATE_LEFT
    assert left[ACTION_ANGLE] == -1.24
    right = analog_action(1.2)
    assert right["action"] == ROTATE_RIGHT
    assert right[ACTION_ANGLE] == 1.2
    # Zigbee2MQTT treats a zero report as rotate_right.
    assert analog_action(0)["action"] == ROTATE_RIGHT


def test_side_up_is_one_based() -> None:
    """Attribute 0x0149 sends 0-5 and the face number is one higher."""

    assert side_up_action(0)[SIDE] == 1
    assert side_up_action(5)[SIDE] == 6


def test_battery_uses_the_ctp_r01_window() -> None:
    """2.85 V is empty, 3.00 V is full, and 2.94 V is 60 percent."""

    assert battery_percentage_remaining(2850) == 0
    assert battery_percentage_remaining(3000) == 200
    assert battery_percentage_remaining(2925) == 100
    assert battery_percentage_remaining(2940) == 120
    assert battery_percentage_remaining(2000) == 0
    assert battery_percentage_remaining(4000) == 200
    assert voltage_attribute_to_volts(29.4) == 2.94
    assert voltage_attribute_to_volts(None) is None


def test_every_action_has_a_trigger() -> None:
    """Each Zigbee2MQTT action is listed, with a trigger per face where it has one."""

    triggers = device_automation_triggers()
    commands = {entry["command"] for entry in triggers.values()}
    assert commands == {
        SHAKE,
        THROW,
        HOLD,
        INACTIVITY,
        ROTATE_LEFT,
        ROTATE_RIGHT,
        SLIDE,
        TAP,
        FLIP180,
        FLIP_TO_SIDE,
        SIDE_UP,
        FLIP90,
    }
    assert triggers[(SLIDE, "face_6")]["args"] == {SIDE: 6}
    assert triggers[(FLIP90, "from_face_3")]["args"] == {ACTION_FROM_SIDE: 3}


def test_v2_quirk_replaces_the_builtin_handler(zigpy_device_from_v2_quirk) -> None:
    """Manufacturer and model select this quirk instead of v1 ``CubeCAGL02``."""

    device = _cube(zigpy_device_from_v2_quirk)
    endpoint = device.endpoints[1]

    assert isinstance(endpoint.power, cube_t1_pro.CubePowerConfiguration)
    assert isinstance(endpoint.opple_cluster, cube_t1_pro.CubeManufacturerCluster)
    assert isinstance(endpoint.multistate_input, cube_t1_pro.CubeMultistateCluster)
    assert isinstance(device.endpoints[3].analog_input, cube_t1_pro.CubeAnalogCluster)
    assert endpoint.power._CONSTANT_ATTRIBUTES[0x0031] == 0x09  # CR2450
    # The older cube keeps its own handler.
    assert cube_aqgl01.CubeAQGL01.signature


def test_multistate_report_fires_the_z2m_action(zigpy_device_from_v2_quirk) -> None:
    """A presentValue report becomes one zha_event with the face arguments."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[2].multistate_input
    listener = mock.MagicMock()
    cluster.add_listener(listener)

    cluster.update_attribute(0x0055, 261)

    listener.zha_send_event.assert_called_once_with(SLIDE, {SIDE: 6, "value": 261})
    assert device.endpoints[1].opple_cluster.get("cube_side") == 6


def test_rotation_report_records_the_angle(zigpy_device_from_v2_quirk) -> None:
    """A negative analog report is rotate_left and stores the floored angle."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[3].analog_input
    listener = mock.MagicMock()
    cluster.add_listener(listener)

    cluster.update_attribute(0x0055, -1.239)

    listener.zha_send_event.assert_called_once_with(
        ROTATE_LEFT, {ACTION_ANGLE: -1.24, "value": -1.239}
    )
    assert device.endpoints[1].opple_cluster.get("action_angle") == -1.24


def test_side_up_attribute_fires_its_own_event(zigpy_device_from_v2_quirk) -> None:
    """Attribute 0x0149 is the scene-mode side up report, separate from a flip."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[1].opple_cluster
    listener = mock.MagicMock()
    cluster.add_listener(listener)

    cluster.update_attribute(0x0149, 0)

    listener.zha_send_event.assert_called_once_with(SIDE_UP, {SIDE: 1, "value": 0})


async def test_heartbeat_sets_battery_and_operation_mode(
    zigpy_device_from_v2_quirk,
) -> None:
    """Tag 1 is voltage, tag 5 minus one is the outage count, and tag 155 is the mode."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[1].opple_cluster
    report = _aqara_report(
        [
            (1, DataTypeId.uint16, t.uint16_t(2940)),
            (3, DataTypeId.int8, t.int8s(21)),
            (5, DataTypeId.uint16, t.uint16_t(4)),
            (155, DataTypeId.uint8, t.uint8_t(1)),
        ]
    )

    cluster.update_attribute(XIAOMI_AQARA_ATTRIBUTE, report)
    await wait_for_zigpy_tasks()

    assert device.endpoints[1].power.get("battery_percentage_remaining") == 120
    assert cluster.get("operation_mode") == 1
    assert cluster.get("power_outage_count") == 3
    assert device.endpoints[1].device_temperature.get("current_temperature") == 2100


async def test_operation_mode_write_waits_for_the_heartbeat(
    zigpy_device_from_v2_quirk,
) -> None:
    """A mode change is queued, then written with the Lumi manufacturer code."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[1].opple_cluster
    calls: list[tuple[dict, int | None]] = []

    async def fake_write(self, attributes, manufacturer=None, **kwargs):
        calls.append((dict(attributes), manufacturer))
        return [[WriteAttributesStatusRecord(Status.SUCCESS)]]

    with mock.patch.object(Cluster, "write_attributes", fake_write):
        await cluster.write_attributes({"operation_mode": 0})
        assert cluster.get("operation_mode") == 0
        assert calls == []

        cluster.update_attribute(
            XIAOMI_AQARA_ATTRIBUTE,
            _aqara_report([(155, DataTypeId.uint8, t.uint8_t(1))]),
        )
        await wait_for_zigpy_tasks()

    assert calls[0] == ({0x0009: 1}, 0x115F)
    assert calls[1] == ({OP_MODE_ATTR: 0}, 0x115F)
    # The heartbeat still carried the old mode. The queued choice stays.
    assert cluster.get("operation_mode") == 0


async def test_failed_mode_write_is_retried(zigpy_device_from_v2_quirk) -> None:
    """A write that raises is put back in the queue for the next heartbeat."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[1].opple_cluster

    async def failing_write(self, attributes, manufacturer=None, **kwargs):
        if 0x0148 in attributes:
            raise TimeoutError
        return [[WriteAttributesStatusRecord(Status.SUCCESS)]]

    with mock.patch.object(Cluster, "write_attributes", failing_write):
        await cluster.write_attributes({"operation_mode": 1})
        cluster.update_attribute(XIAOMI_AQARA_ATTRIBUTE, _aqara_report([]))
        await wait_for_zigpy_tasks()

    assert cluster._pending_mode == 1


def test_hard_switch_report_clears_a_queued_change(zigpy_device_from_v2_quirk) -> None:
    """Five LINK presses report attribute 0x0148 and drop the queued write."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[1].opple_cluster
    cluster._pending_mode = 0

    cluster.update_attribute(OP_MODE_ATTR, 1)

    assert cluster._pending_mode is None
    assert cluster.get("operation_mode") == 1


async def test_cache_only_read_does_not_use_the_radio(
    zigpy_device_from_v2_quirk,
) -> None:
    """Reading the last mode or side must not try to wake the sleeping cube."""

    device = _cube(zigpy_device_from_v2_quirk)
    cluster = device.endpoints[1].opple_cluster
    cluster.update_attribute(OP_MODE_ATTR, 0)

    with mock.patch.object(
        Cluster, "_read_attributes", mock.AsyncMock(side_effect=AssertionError)
    ):
        success, failure = await cluster.read_attributes(["operation_mode"])

    assert success["operation_mode"] == 0
    assert failure == {}


def test_module_imports_under_pytest() -> None:
    """Importing the quirk module is what registers it. Keep the import used."""

    assert cube_t1_pro.MANUFACTURER_CODE == 0x115F
