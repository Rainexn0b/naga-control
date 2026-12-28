# Naga V3 Pro Bluetooth: OpenRazer backend review

**Recommendation:** keep Bluetooth outside the USB mouse driver and ordinary
OpenRazer device list. Start with an opt-in, read-only observer owned by the
OpenRazer user daemon. This is a proposal based on source review; the
[Naga Control hint](bluetooth.md) remains informational.

## What the pinned fork supports

Reviewed `Rainexn0b/openrazer` at `6af8abdce9fae433e53ac187615263b43a54e525`.

- **Registration.** [RazerOrochiV2Bluetooth](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/daemon/openrazer_daemon/hardware/mouse.py#L1372-L1395)
  inherits the receiver's methods and changes its PID from `0094` to `0095`.
  Despite the name, the
  [driver table](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/driver/razermouse_driver.c#L9421-L9427)
  registers both with `HID_USB_DEVICE`, just like Naga wired `1532:00E7`
  and HyperSpeed `1532:00E8`. The [probe](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/driver/razermouse_driver.c#L6948-L6985)
  rejects non-USB HID before creating sysfs attributes. There is no Naga
  `BUS_BLUETOOTH` (`0005`) registration for `068E:00E9`.
- **Discovery.** The [daemon](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/daemon/openrazer_daemon/daemon.py#L442-L536)
  enumerates and monitors HID via pyudev. [Class matching](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/daemon/openrazer_daemon/hardware/device_base.py#L1304-L1323)
  accepts any four-hex bus prefix but requires the class VID/PID and
  `device_type` in sysfs. Adding a Python class alone cannot supply that file.
- **Identity.** `getDevices()` returns serials; clients open
  `/org/razer/device/<serial>`. [DeviceCollection](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/daemon/openrazer_daemon/device.py#L83-L118)
  rejects duplicate IDs and serials. The [Naga serial guard](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/daemon/openrazer_daemon/misc/serial_identity.py)
  covers only the two USB routes, which share a serial. It defers invalid or
  occupied serials before mode writes or publication.
- **Capabilities.** The [Naga classes](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/daemon/openrazer_daemon/hardware/mouse.py#L1035-L1070)
  enable driver mode and inherit setters. The [client](https://github.com/Rainexn0b/openrazer/blob/6af8abdce9fae433e53ac187615263b43a54e525/pylib/openrazer/client/devices/__init__.py#L41-L73)
  derives capabilities from D-Bus methods, including getter/setter pairs for
  DPI and scroll mode. Reusing these classes risks startup writes and false
  capabilities.

## Smallest proposed backend

1. **Isolate ownership.** Default off, with no BlueZ access until explicitly
   enabled. OpenRazer alone observes the existing `org.bluez` owner on the
   system bus without activating it. Expose a separate, versioned snapshot
   method on `org.razer` (session bus): no arguments, returning state,
   generation and optional cached battery percentage. Keep it outside
   `DeviceCollection`, serial paths, persistence,
   profile restore and input handling. Never synthesize a serial or merge
   Bluetooth and USB identities.
2. **Require one eligible peer.** The reported cached `Device1` was paired,
   bonded and **disconnected**. Its `Modalias` (`usb:v068Ep00E9d` plus four
   hex digits) uses BlueZ's USB PnP vendor namespace (`bt_modalias`, source
   `0x0002`), independent of transport. Require that entire pattern,
   a single matching peer across
   adapters, a powered parent adapter, paired and bonded state, no block,
   `Connected` and `ServicesResolved`, and the HID service. Missing or
   inconsistent evidence, duplicates or a competing Naga USB route suppress
   the observation. Check physical USB inventory: an empty `getDevices()`
   can also mean a receiver is still awaiting a serial.
   A name, address, HID tuple or service UUID alone cannot
   establish identity. Even a complete match remains a candidate.
3. **Limit disclosure.** Only accept `org.bluez.Battery1.Percentage` on that
   same device object as a D-Bus byte in `0..100`. Omit missing, invalid or
   invalidated values. Advertised battery and vendor services prove no value
   or settings capability. Export no peer identifiers, raw properties or
   exception text. No scanning, connecting, pairing, GATT operations, mode
   changes, remapping or settings writes.
4. **Retire stale observations.** Subscribe to owner, `ObjectManager` and
   `PropertiesChanged` signals before taking a bounded inventory. Bind each
   result to the unique BlueZ owner, adapter, device object and generation.
   On owner loss, removal, disconnect, USB changes, relevant property changes
   or timeout, invalidate before refreshing. Discard late replies even after
   path reuse. Cancel pending work and remove subscriptions on disable or shutdown.

## Acceptance with fakes

- Disabled or unavailable BlueZ: no activation, no effect on USB discovery.
- A disconnected cache record, lookalike, wrong namespace, missing bond,
  unresolved services, duplicate peers or USB overlap yields no candidate.
- One eligible peer yields only the proposed fields. Exercise absent battery,
  `0`, `100`, wrong type, out-of-range and a battery on a different object.
- Race inventory with disconnect, owner replacement, same-path reconnect and
  shutdown. No stale battery or identity survives. Assert zero device writes,
  no legacy device registration and no private identifiers in output or logs.
