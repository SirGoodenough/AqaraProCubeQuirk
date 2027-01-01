"""ZHA quirk for the Aqara Cube T1 Pro (lumi.remote.cagl02, CTP-R01 / MFCZQ12LM).

Copyright 2026 James Chaloupka

Licensed under the Apache License, Version 2.0. See LICENSE.md.

The stock ZHA handler (``CubeCAGL02``) understands the older cube. On the T1 Pro
it misses scene mode, throw, hold, the one-minute inactivity report, and the
operation-mode switch. This quirk follows the Zigbee2MQTT action map so ZHA
fires the same actions, with the same face and angle arguments.

Grok (xAI) tied these sources together into this quirk.

Sources, kept as the contributors of that behavior:

* Ross Campbell (rcampbel3), tested ZHA quirk and notes for firmware 0x0000001c
  on HA 2026.12.3 / ZHA 2.5.2 / zha-quirks 2.5.1:
  https://community.home-assistant.io/t/aqara-cube-t1-pro-anyone-got-any-advice-for-getting-it-working/635330/43
* Sir_Goodenough, operation-mode guidance in that same thread:
  https://community.home-assistant.io/t/aqara-cube-t1-pro-anyone-got-any-advice-for-getting-it-working/635330
* Lu Ji (JJPro), Aqara Magic Cube T1 Pro converter, later merged into Zigbee2MQTT:
  https://github.com/JJPro/CTP-R01-converter
* Maintained converter the action numbers are checked against:
  https://github.com/Koenkk/zigbee-herdsman-converters/blob/master/src/lib/lumi.ts
  (``lumi_action_multistate`` for model ``CTP-R01``, ``lumi_action_analog``,
  ``lumi_cube_operation_mode``).

Drop this file in the directory set as ``zha: custom_quirks_path`` and reload ZHA.
"""

from __future__ import annotations

import logging
import math
import sys
from typing import Any, Final

_LOGGER = logging.getLogger(__name__)

MANUFACTURER_CODE: Final = 0x115F  # Lumi, 4447 decimal
OP_MODE_ATTR: Final = 0x0148
EVENT_MODE_ATTR: Final = 0x0009
SIDE_UP_ATTR: Final = 0x0149
PRESENT_VALUE_ATTR: Final = 0x0055

CUBE_SIDE_ATTR: Final = 0xFC10
ACTION_FROM_SIDE_ATTR: Final = 0xFC11
ACTION_ANGLE_ATTR: Final = 0xFC12
POWER_OUTAGE_COUNT_ATTR: Final = 0xFC13

# Zigbee2MQTT scales this cube from 2.85 V (empty) to 3.00 V (full).
BATTERY_MIN_MV: Final = 2850
BATTERY_MAX_MV: Final = 3000

SHAKE: Final = "shake"
THROW: Final = "throw"
TAP: Final = "tap"
SLIDE: Final = "slide"
FLIP180: Final = "flip180"
FLIP90: Final = "flip90"
HOLD: Final = "hold"
SIDE_UP: Final = "side_up"
ROTATE_LEFT: Final = "rotate_left"
ROTATE_RIGHT: Final = "rotate_right"
INACTIVITY: Final = "1_min_inactivity"
FLIP_TO_SIDE: Final = "flip_to_side"

SIDE: Final = "side"
ACTION_FROM_SIDE: Final = "action_from_side"
ACTION_ANGLE: Final = "action_angle"
VALUE: Final = "value"

ACTION_MODE: Final = "action_mode"
SCENE_MODE: Final = "scene_mode"


def voltage_attribute_to_volts(raw: Any) -> float | None:
    """Convert the ZCL battery_voltage attribute (units of 0.1 V) to volts."""

    if raw is None:
        return None
    return round(float(raw) / 10, 2)


def battery_percentage_remaining(voltage_mv: int) -> int:
    """Return ZCL ``battery_percentage_remaining`` (percent times 2).

    Same line Zigbee2MQTT uses for the CTP-R01: 2850 mV is 0%, 3000 mV is 100%.
    """

    voltage_mv = max(BATTERY_MIN_MV, min(BATTERY_MAX_MV, int(voltage_mv)))
    slope = 200 / (BATTERY_MAX_MV - BATTERY_MIN_MV)
    return round((voltage_mv - BATTERY_MIN_MV) * slope)


def multistate_action(value: int) -> dict[str, Any] | None:
    """Map a Cube T1 Pro multistate ``presentValue`` the way Zigbee2MQTT does.

    Returns an action payload, or ``None`` when Zigbee2MQTT would ignore the code.
    ``value`` is included so automations can see the raw report.
    """

    value = int(value)
    payload: dict[str, Any] | None
    if value == 0:
        payload = {"action": SHAKE}
    elif value == 1:
        payload = {"action": THROW}
    elif value == 2:
        payload = {"action": INACTIVITY}
    elif value == 4:
        payload = {"action": HOLD}
    elif value >= 1024:
        payload = {"action": FLIP_TO_SIDE, SIDE: value - 1023}
    elif value >= 512:
        payload = {"action": TAP, SIDE: value - 511}
    elif value >= 256:
        payload = {"action": SLIDE, SIDE: value - 255}
    elif value >= 128:
        payload = {
            "action": FLIP180,
            SIDE: value - 127,
            ACTION_FROM_SIDE: 7 - value + 127,
        }
    elif value >= 64:
        payload = {
            "action": FLIP90,
            SIDE: (value % 8) + 1,
            ACTION_FROM_SIDE: math.floor((value - 64) / 8) + 1,
        }
    else:
        return None
    payload[VALUE] = value
    return payload


def analog_action(value: float) -> dict[str, Any]:
    """Map an analog rotation report. Negative is left, everything else is right."""

    angle = math.floor(float(value) * 100) / 100
    return {
        "action": ROTATE_LEFT if value < 0 else ROTATE_RIGHT,
        ACTION_ANGLE: angle,
        VALUE: value,
    }


def side_up_action(raw_side: int) -> dict[str, Any]:
    """Map manufacturer attribute 0x0149. The cube sends 0-5; faces are 1-6."""

    raw_side = int(raw_side)
    return {"action": SIDE_UP, SIDE: raw_side + 1, VALUE: raw_side}


def device_automation_triggers() -> dict[tuple[str, str], dict[str, Any]]:
    """Device triggers for every Zigbee2MQTT cube action, including each face."""

    triggers: dict[tuple[str, str], dict[str, Any]] = {
        (SHAKE, "cube"): {"command": SHAKE},
        (THROW, "cube"): {"command": THROW},
        (HOLD, "cube"): {"command": HOLD},
        (INACTIVITY, "cube"): {"command": INACTIVITY},
        (ROTATE_LEFT, "cube"): {"command": ROTATE_LEFT},
        (ROTATE_RIGHT, "cube"): {"command": ROTATE_RIGHT},
    }
    for action in (SLIDE, TAP, FLIP180, FLIP_TO_SIDE, SIDE_UP):
        triggers[(action, "any")] = {"command": action}
        for face in range(1, 7):
            triggers[(action, f"face_{face}")] = {
                "command": action,
                "args": {SIDE: face},
            }
    triggers[(FLIP90, "any")] = {"command": FLIP90}
    for face in range(1, 7):
        triggers[(FLIP90, f"to_face_{face}")] = {
            "command": FLIP90,
            "args": {SIDE: face},
        }
        triggers[(FLIP90, f"from_face_{face}")] = {
            "command": FLIP90,
            "args": {ACTION_FROM_SIDE: face},
        }
    return triggers


def _load_quirk() -> None:
    """Register the quirk. Imported names exist only inside Home Assistant."""

    import zigpy.types as t
    from zigpy.zcl.clusters.general import (
        AnalogInput,
        MultistateInput,
        OnOff,
        PowerConfiguration,
    )
    from zigpy.zcl.foundation import DataTypeId, ZCLAttributeDef

    from zhaquirks import CustomCluster
    from zhaquirks.builder import (
        EntityType,
        QuirkBuilder,
        SensorDeviceClass,
        SensorStateClass,
    )
    from zhaquirks.const import BatterySize, ZHA_SEND_EVENT
    from zhaquirks.xiaomi import (
        BATTERY_SIZE_ATTR,
        DeviceTemperatureCluster,
        XiaomiAqaraE1Cluster,
        XiaomiPowerConfiguration,
        XIAOMI_AQARA_ATTRIBUTE_E1,
        XIAOMI_ATTR_5,
    )

    class OperationMode(t.enum8):
        """Cube operation mode, attribute 0x0148. 0 is action, 1 is scene."""

        action_mode = 0
        scene_mode = 1

    class CubePowerConfiguration(XiaomiPowerConfiguration):
        """Battery percentage on the CTP-R01 2850-3000 mV line."""

        MIN_VOLTS_MV = BATTERY_MIN_MV
        MAX_VOLTS_MV = BATTERY_MAX_MV

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            # The T1 Pro takes a CR2450. The parent fills this from the device,
            # which a v2 quirk does not set, so it would otherwise stay Unknown.
            self._CONSTANT_ATTRIBUTES[BATTERY_SIZE_ATTR] = BatterySize.CR2450

        def _update_battery_percentage(self, voltage_mv: int) -> None:
            self._update_attribute(
                self.BATTERY_PERCENTAGE_REMAINING,
                battery_percentage_remaining(voltage_mv),
            )

    class CubeManufacturerCluster(XiaomiAqaraE1Cluster):
        """Aqara manufacturer cluster 0xFCC0.

        Manufacturer-specific traffic uses Lumi's code. Without it the cube
        ignores writes to 0x0009 and 0x0148.

        Operation-mode writes are queued. The cube sleeps, and it only accepts
        the write during the hourly heartbeat, after a LINK press, or after a
        throw that makes it send that heartbeat. Zigbee2MQTT does the same.
        """

        manufacturer_id_override = MANUFACTURER_CODE

        class AttributeDefs(XiaomiAqaraE1Cluster.AttributeDefs):
            """Manufacturer attributes, plus local copies of the last gesture."""

            event_mode: Final = ZCLAttributeDef(
                id=EVENT_MODE_ATTR,
                type=t.uint8_t,
                zcl_type=DataTypeId.uint8,
                access="rw",
                manufacturer_code=MANUFACTURER_CODE,
            )
            operation_mode: Final = ZCLAttributeDef(
                id=OP_MODE_ATTR,
                type=OperationMode,
                zcl_type=DataTypeId.enum8,
                access="rw",
                manufacturer_code=MANUFACTURER_CODE,
            )
            aqara_attributes: Final = ZCLAttributeDef(
                id=XIAOMI_AQARA_ATTRIBUTE_E1,
                type=t.LVBytes,
                zcl_type=DataTypeId.octstr,
                access="rp",
                manufacturer_code=MANUFACTURER_CODE,
            )
            cube_side: Final = ZCLAttributeDef(
                id=CUBE_SIDE_ATTR,
                type=t.uint8_t,
                zcl_type=DataTypeId.uint8,
                access="r",
            )
            action_from_side: Final = ZCLAttributeDef(
                id=ACTION_FROM_SIDE_ATTR,
                type=t.uint8_t,
                zcl_type=DataTypeId.uint8,
                access="r",
            )
            action_angle: Final = ZCLAttributeDef(
                id=ACTION_ANGLE_ATTR,
                type=t.Single,
                zcl_type=DataTypeId.single,
                access="r",
            )
            power_outage_count: Final = ZCLAttributeDef(
                id=POWER_OUTAGE_COUNT_ATTR,
                type=t.uint16_t,
                zcl_type=DataTypeId.uint16,
                access="r",
            )

        # Not read from the air. The cube is asleep, and these are filled from reports.
        _CACHE_ONLY = frozenset(
            {
                OP_MODE_ATTR,
                CUBE_SIDE_ATTR,
                ACTION_FROM_SIDE_ATTR,
                ACTION_ANGLE_ATTR,
                POWER_OUTAGE_COUNT_ATTR,
            }
        )

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self._pending_mode: int | None = None
            self._event_mode_written = False
            self._flushing = False
            self._sending_mode = False
            self._applying_local_mode = False
            # While a queued mode write is in flight, the heartbeat still carries
            # the old mode in tag 155. Ignore that one report.
            self._hold_reported_mode = False

        def _schedule(self, coro: Any) -> None:
            schedule = getattr(self, "create_catching_task", None)
            if schedule is not None:
                schedule(coro)
                return
            self.endpoint.device.application.create_task(coro)

        def _mode_int(self, value: Any) -> int:
            if isinstance(value, OperationMode):
                return int(value)
            if isinstance(value, str):
                return int(OperationMode[value])
            return int(value)

        def record_action(self, fields: dict[str, Any]) -> None:
            """Copy side and angle from a gesture onto the sensor attributes."""

            if (side := fields.get(SIDE)) is not None:
                self._update_attribute(CUBE_SIDE_ATTR, int(side))
            if (origin := fields.get(ACTION_FROM_SIDE)) is not None:
                self._update_attribute(ACTION_FROM_SIDE_ATTR, int(origin))
            if (angle := fields.get(ACTION_ANGLE)) is not None:
                self._update_attribute(ACTION_ANGLE_ATTR, float(angle))

        def _update_attribute(self, attrid: int, value: Any) -> None:
            if (
                attrid == OP_MODE_ATTR
                and not self._applying_local_mode
                and not self._sending_mode
            ):
                # A report of 0x0148 is the five-press LINK hard switch.
                self._pending_mode = None
            elif (
                attrid == OP_MODE_ATTR
                and self._sending_mode
                and self._pending_mode is not None
            ):
                # A newer selection arrived while the previous write was in flight.
                return
            super()._update_attribute(attrid, value)
            if attrid == SIDE_UP_ATTR and value is not None:
                payload = side_up_action(int(value))
                action = payload.pop("action")
                self.record_action(payload)
                self.listener_event(ZHA_SEND_EVENT, action, payload)

        async def read_attributes(
            self,
            attributes: list[Any],
            allow_cache: bool = False,
            only_cache: bool = False,
            manufacturer: int | None = None,
        ) -> tuple[dict[Any, Any], dict[Any, Any]]:
            """Serve derived attributes from the cache so a read does not wake the cube."""

            local: list[Any] = []
            remote: list[Any] = []
            for attribute in attributes:
                attr_id = self.find_attribute(attribute).id
                if attr_id in self._CACHE_ONLY:
                    local.append(attribute)
                else:
                    remote.append(attribute)
            success: dict[Any, Any] = {}
            failure: dict[Any, Any] = {}
            if local:
                cached, missed = await super().read_attributes(
                    local,
                    allow_cache=True,
                    only_cache=True,
                    manufacturer=manufacturer,
                )
                success.update(cached)
                failure.update(missed)
            if remote:
                cached, missed = await super().read_attributes(
                    remote,
                    allow_cache=allow_cache,
                    only_cache=only_cache,
                    manufacturer=manufacturer,
                )
                success.update(cached)
                failure.update(missed)
            return success, failure

        async def write_attributes(
            self,
            attributes: dict[Any, Any],
            manufacturer: int | None = None,
            **kwargs: Any,
        ) -> list[Any]:
            """Queue an operation-mode change instead of writing to a sleeping cube."""

            if self._sending_mode:
                return await super().write_attributes(
                    attributes, manufacturer=manufacturer, **kwargs
                )

            remaining = dict(attributes)
            requested: int | None = None
            for key in list(remaining):
                attr_id = key.id if isinstance(key, ZCLAttributeDef) else key
                if attr_id in (OP_MODE_ATTR, "operation_mode"):
                    requested = self._mode_int(remaining.pop(key))
            if requested is not None:
                self._pending_mode = requested
                self._applying_local_mode = True
                try:
                    self._update_attribute(OP_MODE_ATTR, OperationMode(requested))
                finally:
                    self._applying_local_mode = False
                _LOGGER.info(
                    "Cube operation mode %s is queued. It is applied the next time the "
                    "cube wakes: press LINK once with the lid open, or toss the cube. "
                    "It also wakes by itself about once an hour. Five LINK presses "
                    "toggles the mode on the cube itself.",
                    OperationMode(requested).name,
                )
            if not remaining:
                from zigpy.zcl.foundation import Status, WriteAttributesStatusRecord

                return [[WriteAttributesStatusRecord(Status.SUCCESS)]]
            return await super().write_attributes(
                remaining,
                manufacturer=MANUFACTURER_CODE if manufacturer is None else manufacturer,
                **kwargs,
            )

        async def bind(self, **kwargs: Any) -> Any:
            """Bind, then try the setup writes while the cube may still be awake."""

            result = await super().bind(**kwargs)
            self._on_config_window()
            return result

        def _handle_attribute_event(self, event: Any) -> None:
            if event.attribute_id == XIAOMI_AQARA_ATTRIBUTE_E1:
                # The heartbeat is the configuration window. Write before we
                # publish the mode carried in this same report, which is still
                # the previous mode when a change is pending.
                self._on_config_window()
            super()._handle_attribute_event(event)
            if event.attribute_id == XIAOMI_AQARA_ATTRIBUTE_E1 and event.value:
                self._consume_heartbeat(event.value)

        def _on_config_window(self) -> None:
            if self._flushing:
                return
            mode = self._pending_mode
            self._pending_mode = None
            if mode is None and self._event_mode_written:
                return
            if mode is not None:
                self._hold_reported_mode = True
            self._flushing = True
            self._schedule(self._flush_window(mode))

        async def _flush_window(self, mode: int | None) -> None:
            try:
                await self._send_event_mode()
                if mode is not None:
                    await self._send_mode(mode)
            finally:
                self._flushing = False
                self._hold_reported_mode = False

        async def _send_event_mode(self) -> None:
            if self._event_mode_written:
                return
            try:
                await super().write_attributes(
                    {EVENT_MODE_ATTR: 1}, manufacturer=MANUFACTURER_CODE
                )
            except Exception:
                _LOGGER.debug(
                    "Cube event-mode write failed; it will be retried on the next wake",
                    exc_info=True,
                )
                return
            self._event_mode_written = True
            _LOGGER.info("Cube event mode (attribute 0x0009) is set")

        async def _send_mode(self, mode: int) -> None:
            self._sending_mode = True
            try:
                await super().write_attributes(
                    {OP_MODE_ATTR: mode}, manufacturer=MANUFACTURER_CODE
                )
            except Exception:
                _LOGGER.warning(
                    "Cube operation mode write failed; it will be retried on the next wake"
                )
                if self._pending_mode is None:
                    self._pending_mode = mode
                return
            finally:
                self._sending_mode = False
            _LOGGER.info(
                "Cube operation mode write was accepted (%s)",
                OperationMode(mode).name,
            )

        def _consume_heartbeat(self, value: bytes) -> None:
            try:
                parsed = self._parse_aqara_attributes(value)
            except Exception:
                _LOGGER.debug("Failed to parse cube heartbeat", exc_info=True)
                return
            if self._pending_mode is None and not self._hold_reported_mode:
                mode = parsed.get("0xff01-155")
                if mode in (0, 1):
                    self._applying_local_mode = True
                    try:
                        self._update_attribute(OP_MODE_ATTR, OperationMode(int(mode)))
                    finally:
                        self._applying_local_mode = False
            outage = parsed.get(XIAOMI_ATTR_5)
            if isinstance(outage, int):
                # Zigbee2MQTT publishes this tag minus one.
                self._update_attribute(POWER_OUTAGE_COUNT_ATTR, max(outage - 1, 0))

    class _GestureCluster(CustomCluster):
        """Shared helper that forwards a decoded gesture to ZHA and the sensors."""

        def _emit(self, payload: dict[str, Any] | None) -> None:
            if not payload:
                return
            action = payload.pop("action")
            manufacturer = self.endpoint.device.endpoints[1].in_clusters.get(0xFCC0)
            if manufacturer is not None and hasattr(manufacturer, "record_action"):
                manufacturer.record_action(payload)
            self.listener_event(ZHA_SEND_EVENT, action, payload)

    class CubeMultistateCluster(_GestureCluster, MultistateInput):
        """Endpoint 2 (and 1) multistate input, with the T1 Pro action codes."""

        def _update_attribute(self, attrid: int, value: Any) -> None:
            super()._update_attribute(attrid, value)
            if attrid != PRESENT_VALUE_ATTR or value is None:
                return
            payload = multistate_action(int(value))
            if payload is None:
                _LOGGER.debug("Cube T1 Pro ignored multistate value %s", value)
                return
            self._emit(payload)

    class CubeAnalogCluster(_GestureCluster, AnalogInput):
        """Endpoint 3 analog input. The present value is the rotation in degrees."""

        def _update_attribute(self, attrid: int, value: Any) -> None:
            super()._update_attribute(attrid, value)
            if attrid != PRESENT_VALUE_ATTR or value is None:
                return
            self._emit(analog_action(float(value)))

    (
        QuirkBuilder("LUMI", "lumi.remote.cagl02")
        .friendly_name(model="Cube T1 Pro", manufacturer="Aqara")
        .skip_configuration()
        # The OnOff cluster toggles on gestures and shows up as a switch.
        # Zigbee2MQTT ignores those reports.
        .removes(OnOff.cluster_id, endpoint_id=1)
        .replaces(CubePowerConfiguration, endpoint_id=1)
        .adds(DeviceTemperatureCluster, endpoint_id=1)
        .adds(CubeManufacturerCluster, endpoint_id=1)
        .replace_cluster_occurrences(
            CubeMultistateCluster, replace_client_instances=False
        )
        .replace_cluster_occurrences(CubeAnalogCluster, replace_client_instances=False)
        .prevent_default_entity_creation(cluster_id=MultistateInput.cluster_id)
        .prevent_default_entity_creation(cluster_id=AnalogInput.cluster_id)
        .enum(
            attribute_name="operation_mode",
            enum_class=OperationMode,
            cluster_id=CubeManufacturerCluster.cluster_id,
            endpoint_id=1,
            translation_key="operation_mode",
            fallback_name="Operation mode",
        )
        .sensor(
            attribute_name="cube_side",
            cluster_id=CubeManufacturerCluster.cluster_id,
            endpoint_id=1,
            translation_key="cube_side",
            fallback_name="Cube side",
            suggested_display_precision=0,
        )
        .sensor(
            attribute_name="action_from_side",
            cluster_id=CubeManufacturerCluster.cluster_id,
            endpoint_id=1,
            translation_key="action_from_side",
            fallback_name="Action from side",
            suggested_display_precision=0,
        )
        .sensor(
            attribute_name="action_angle",
            cluster_id=CubeManufacturerCluster.cluster_id,
            endpoint_id=1,
            state_class=SensorStateClass.MEASUREMENT,
            translation_key="action_angle",
            fallback_name="Action angle",
            unit="°",
            suggested_display_precision=2,
        )
        .sensor(
            attribute_name="power_outage_count",
            cluster_id=CubeManufacturerCluster.cluster_id,
            endpoint_id=1,
            entity_type=EntityType.DIAGNOSTIC,
            state_class=SensorStateClass.TOTAL_INCREASING,
            translation_key="power_outage_count",
            fallback_name="Power outage count",
            suggested_display_precision=0,
        )
        .sensor(
            attribute_name="battery_voltage",
            cluster_id=PowerConfiguration.cluster_id,
            endpoint_id=1,
            entity_type=EntityType.DIAGNOSTIC,
            device_class=SensorDeviceClass.VOLTAGE,
            state_class=SensorStateClass.MEASUREMENT,
            # The ZCL attribute is in units of 0.1 V (29.4 means 2.94 V).
            attribute_converter=voltage_attribute_to_volts,
            unit="V",
            translation_key="battery_voltage",
            fallback_name="Battery voltage",
            suggested_display_precision=2,
        )
        .device_automation_triggers(device_automation_triggers())
        .add_to_registry()
    )


# This repository's ``zhaquirks`` package exists so the file path matches
# upstream. Registration still waits for zigpy, which is what Home Assistant
# and zha-device-handlers provide. A marker in ``sys.modules`` keeps the
# drop-in file from registering the same device a second time.
_REGISTERED = "zhaquirks._cube_t1_pro_registered"
if _REGISTERED not in sys.modules:
    try:
        import zigpy.types  # noqa: F401
    except ImportError:
        zigpy = None
    else:
        sys.modules[_REGISTERED] = sys.modules[__name__]
        _load_quirk()
