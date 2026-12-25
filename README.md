# Aqara Cube T1 Pro quirk for ZHA

Custom Zigbee quirk for the Aqara Cube T1 Pro (`lumi.remote.cagl02`, model CTP-R01,
also sold as MFCZQ12LM). It makes ZHA report the same actions as Zigbee2MQTT.

The built-in ZHA handler was written for the older cube. On the T1 Pro it leaves
the cube in scene mode, drops throw / hold / inactivity, and does not expose the
operation-mode switch. This quirk replaces that handler for this model.

## 🧀 If you want to support me

Buy me a Coffee: https://www.buymeacoffee.com/SirGoodenough

PayPal one-off donation link: https://www.paypal.me/SirGoodenough

#WhatAreWeFixingToday  #SirGoodEnough

## Credits

[Grok](https://x.ai) (xAI) tied the sources below together into this quirk.

The behavior comes from people who already decoded this cube:

* Ross Campbell ([rcampbel3](https://community.home-assistant.io/u/rcampbel3)) wrote
  and tested the ZHA quirk this builds on (manufacturer cluster, throw, inactivity,
  hold, device temperature), on Home Assistant 2026.12.3, ZHA 2.5.2, zha-quirks
  2.5.1, Connect ZBT-2, cube firmware `0x0000001c`.
  [Community post](https://community.home-assistant.io/t/aqara-cube-t1-pro-anyone-got-any-advice-for-getting-it-working/635330/43).
* [Sir_Goodenough](https://community.home-assistant.io/u/Sir_Goodenough) documented
  action mode versus scene mode, and how to wake the cube so a mode write lands,
  in that same thread:
  [Aqara Cube T1 Pro](https://community.home-assistant.io/t/aqara-cube-t1-pro-anyone-got-any-advice-for-getting-it-working/635330).
* Lu Ji ([JJPro](https://github.com/JJPro)) wrote the original Zigbee2MQTT converter,
  [CTP-R01-converter](https://github.com/JJPro/CTP-R01-converter). The action numbers,
  the face math, the 2.85 V–3.00 V battery line, and the “write the mode on the
  next heartbeat” switch are that converter, as maintained in
  [zigbee-herdsman-converters `lumi.ts`](https://github.com/Koenkk/zigbee-herdsman-converters/blob/master/src/lib/lumi.ts)
  for model `CTP-R01`.

## Install

1. Copy `aqara_cube_t1_pro.py` to your custom quirks directory, for example
   `/config/custom_zha_quirks/aqara_cube_t1_pro.py`.
2. Point ZHA at that directory:

```yaml
zha:
  custom_quirks_path: /config/custom_zha_quirks
```

3. Reload the ZHA integration. The device page should name this quirk instead of
   `zhaquirks.xiaomi.aqara.cube_aqgl01.CubeCAGL02`.

The quirk matches manufacturer `LUMI` and model `lumi.remote.cagl02`, so it is
used instead of the built-in v1 handler.

## What you get

Zigbee2MQTT actions, as `zha_event` commands. The event `args` carry the same
fields Z2M publishes: `side`, `action_from_side`, `action_angle`, and the raw
`value`.

| Command | When it fires | Args |
| --- | --- | --- |
| `shake` | Shake | |
| `throw` | Throw | |
| `tap` | Double tap, action mode | `side` 1–6 |
| `slide` | Slide, action mode | `side` 1–6 |
| `flip90` | 90° flip, action mode | `side` (face now up), `action_from_side` |
| `flip180` | 180° flip, action mode | `side`, `action_from_side` (the opposite face) |
| `hold` | Hold, scene mode | |
| `side_up` | Face changed, scene mode (attribute 0x0149) | `side` 1–6 |
| `flip_to_side` | Face report 1024–1029, scene mode | `side` 1–6 |
| `rotate_left` | Rotate counter-clockwise | `action_angle` (degrees, two decimals) |
| `rotate_right` | Rotate clockwise, including a zero report | `action_angle` |
| `1_min_inactivity` | About once a minute after you set the cube down | |

Device automations are listed per face (`slide` / `face_1` … `face_6`, and `any`).
`flip90` has `to_face_N` and `from_face_N`.

Sensors and controls, matching the Z2M exposes:

* **Operation mode** select: `action_mode` or `scene_mode`.
* **Cube side**, **Action from side**, **Action angle**.
* **Battery**, with the Z2M curve (2.85 V empty, 3.00 V full). 2.94 V is about 60%.
* **Battery voltage** diagnostic, in volts.
* **Power outage count** diagnostic, from heartbeat tag 5, minus one, as Z2M does.
* **Device temperature**, from heartbeat tag 3. This is the board sensor.
  Zigbee2MQTT currently drops tag 3 for this model because some firmware reports
  a constant 25 °C. rcampbel3’s cube on firmware `0x1c` reports a real temperature,
  so the sensor is kept.
* The OnOff cluster is removed. Out of the box it shows up as a switch that
  toggles when you gesture. Zigbee2MQTT ignores those reports.

The cube’s OTA cluster is left in place.

## Operation mode

Scene mode is the default. It reports shake, rotate, hold, side up, flip to side,
and the one-minute inactivity. Action mode adds slide, tap, flip 90, and flip 180,
which is the classic cube.

The select does not write immediately. The cube sleeps, and a write sent while it
is asleep times out. The quirk stores the choice and writes attribute `0x0148`
(manufacturer code `0x115F`) the next time the cube sends its `0xF7` heartbeat.
That happens about once an hour. To do it now, open the lid and press LINK once,
or toss the cube (no backward motion). The log says when the write is queued and
when the cube accepts it.

Five presses of LINK toggles the mode on the cube itself. That report updates the
select. In the `0xF7` payload, tag `0x9B` (155) is 0 for action mode and 1 for
scene mode.

On each wake until one write succeeds, the quirk also writes attribute `0x0009 = 1`.
That is the Zigbee2MQTT configure step, and it is what makes the cube send gesture
reports to a coordinator that is not an Aqara hub.

## Notes from the cubes this was decoded on

From rcampbel3’s testing, which matches other reports in the thread:

* Tap often never arrives, even with a sharp double knock on a hard surface.
* A throw is often reported as a flip instead of code 1.
* Holding LINK too long can make the cube leave the network (`0xFCC0` attribute
  `0x00FC` = false). Pair it again if it goes silent. Use a single short press
  to wake it for a mode write.

These limits are the cube, not the quirk. The codes are still decoded when the
cube sends them.

## Develop

The action math is covered without Home Assistant:

```bash
python3 -m unittest tests/test_aqara_cube_t1_pro.py
```

The quirk body registers itself only when `zhaquirks` imports, which it does
inside Home Assistant.

## License

[Creative Commons Attribution-NonCommercial 4.0 International](https://creativecommons.org/licenses/by-nc/4.0/),
the same license as [HA_Blueprints](https://github.com/SirGoodenough/HA_Blueprints).
The full text is in [LICENSE](LICENSE). Copyright (c) 2022 James Chaloupka.
