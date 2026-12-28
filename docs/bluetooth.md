# Naga V3 Pro Bluetooth metadata diagnostic

Use this check to answer one question: does Linux currently list
one HID record matching the Bluetooth IDs observed for a Naga V3 Pro?

From a source checkout on Linux, as a regular user with Python 3.12 or newer:

```bash
python3 src/naga_control/diagnostics/bluetooth.py
```

The script uses only the Python standard library. It runs once and prints a
fixed summary. `--help` shows usage without scanning. AppImages built from
this development branch also accept `bluetooth-check` as their first argument
and skip OpenRazer setup for that command. **The v0.6.3 release does not have
this command or the Device tab hint below.**

| Exit | Meaning |
| --- | --- |
| 0 | One Bluetooth HID metadata candidate. Identity and device support remain unverified. |
| 1 | No matching entry in the HID bus index at scan time. This says nothing about pairing or power. |
| 2 | Multiple candidate entries. The script stops without choosing one. |
| 3 | Inconclusive: the metadata is missing, unreadable, inconsistent or changed during the scan. |
| 64 | Invalid arguments. The script accepts no names, addresses or paths. |

## Device tab in development builds

When the service reports no supported USB connection, the Device tab can
show a possible Bluetooth match. The mouse may work as a normal pointer.
To change settings or use button mappings, connect a USB data cable or the
original HyperSpeed receiver, one at a time. The hint disappears on the next
refresh when a supported connection takes over or the service goes offline.

The service checks HID metadata only when a client requests `GetSnapshot`
and the snapshot is `absent` with no transport or hardware error. This includes
the GUI's regular refresh. The read runs outside the service event loop.
Overlapping requests share a read with a 250 ms deadline. A timeout, ambiguity,
read error or changed connection generation suppresses the hint. Only the
optional boolean `bluetooth_candidate: true` crosses D-Bus. The reported
transport remains `null`, and older services can omit the field.

## What the check reads

One Linux observation had `HID_ID=0005:0000068E:000000E9` and a Naga V3 Pro
model label. The tuple is `BUS_BLUETOOTH` (`0005`), vendor `068E`, product
`00E9`. The Bluetooth vendor value differs from the USB vendor `1532`.

The check lists `/sys/bus/hid/devices` and filters by the exact bus, vendor
and product in the kernel entry name. Only for a single candidate does it
follow the bus link into `/sys/devices` and read the `uevent` metadata file.
It requires exactly one matching `HID_ID`. It ignores the display name and
all other fields. Output includes no addresses, device names, instance
numbers, serials, paths, exception text or details about unrelated devices.

## Limits

HID metadata can be supplied by a virtual device. A candidate cannot establish
physical identity, pairing, connectivity, available buttons or OpenRazer
support. The script never pairs, issues Bluetooth commands, uses D-Bus,
reads input events or report descriptors, opens device nodes, grabs devices
or writes settings.

This check grants no input or hardware access. Production discovery still
requires a matching physical USB ancestor (`1532:00E7` wired or `1532:00E8`
HyperSpeed), and hardware operations still require OpenRazer. On 2026-12-28,
the source check returned one candidate while the mouse was in Bluetooth
mode. The automated tests use synthetic sysfs trees.

## Optional BlueZ profile comparison

For development, run this separate check from the checkout as an ordinary
user on a Linux system with `/usr/bin/busctl` and JSON output support:

```sh
python3 -I -B -S scripts/bluetooth_bluez_check.py
```

This makes one `GetManagedObjects` call to an already running BlueZ on the
system bus with service activation and interactive authorization disabled.
The response can contain private data about other devices. The script processes
it in memory and prints a fixed summary. It never starts discovery, connects,
pairs, reads a characteristic, subscribes to notifications or sends a write.
It runs independently of the app, the service and `bluetooth-check`.

| Exit | BlueZ observation |
| --- | --- |
| 0 | One connected, paired, services-resolved record matches the captured profile. The summary also notes `Battery1` if exposed on that record. |
| 1 | No matching model identifier. BlueZ may omit this optional property. |
| 2 | More than one matching device, service or characteristic. |
| 3 | BlueZ, the tool or required metadata was unavailable or unreadable. |
| 4 | The model record is disconnected, unpaired or still resolving services. |
| 5 | The expected primary service, characteristics or flags were missing. |
| 64 | Invocation refused. Run without arguments as a regular Linux user. |

On 2026-12-28, while the mouse was wired, BlueZ retained a **disconnected**
paired and bonded record with `Device1.Modalias` matching `usb:v068Ep00E9d`
plus four hex digits. The `usb:` prefix identifies the PnP vendor ID source
in [BlueZ's `bt_modalias`](https://github.com/bluez/bluez/blob/master/src/uuid-helper.c).
The same record listed HID, battery and vendor service UUIDs. Cached UUIDs
do not prove current availability. A connected check still needs the GATT
objects linked to that device. Neither diagnostic authorizes input access
or settings, and the two records are not joined into a physical identity.

### Attended wired → Bluetooth → wired check (2026-12-28)

With the wired mouse disconnected and no receiver or dock attached, the
operator confirmed normal pointer movement over Bluetooth. The HID check
returned one candidate. BlueZ 5.88 reported one matching paired, bonded,
connected, unblocked device on a powered adapter with services resolved.
The HID service, vendor service, all three characteristic declarations
and their required flags matched. The same object's `Battery1.Percentage`
was a byte in range. This was a single cached sample; accuracy and updates
after sleep or reconnection remain untested.

The installed v0.6.3 service reported `absent`, no transport and no observed
settings. A separate offscreen check at `5ba263c` used that snapshot and the
live HID metadata with the development IPC handler and Device tab. It showed
the hint. After wired reconnection, BlueZ reported disconnected, the Bluetooth
HID record disappeared and the development view cleared the hint without a
probe. The development service was not installed or given control of input.
See the [wired button results](hardware-validation.md#wired-and-bluetooth-transition-2026-12-28).

## Evidence and remaining work

The OpenRazer `6af8abdc` driver registers the two USB transports. Its
`00E8` wireless ID refers to the receiver. The Bluetooth record cannot be
substituted for that receiver. See the [OpenRazer source review](bluetooth-openrazer.md)
for the USB probe restrictions and the proposed read-only Bluetooth observer.

The [community captures for OpenRazer PR #2904](https://github.com/openrazer/openrazer/pull/2904#issuecomment-8138160402)
report the same `068E:00E9` tuple on Windows 11 with Synapse 4.0.896 and
firmware 1.1.0.0. On 2026-12-28 we checked all 20 entries in the archive's
checksum manifest and confirmed Bluetooth LE writes and notifications in
each of the four recordings (body and 2-, 6- and 12-button plates). Archive
SHA-256: `d51e6d3912468761b529ee7f7411f9531fb2ad6ad38136232d9ed9ce35fda2ab`.

All four recordings declare the primary service
`52401523-f97c-7f90-0e7f-6c6f4e36db1c` and three characteristics with the same
UUID suffix. The leading groups are `52401524` (write and write without
response), `52401525` and `52401526` (both read and notify). Declaration
frames in service/characteristic order: body 13/16/18/20, 12-button
14/16/18/20, 2-button 43/45/47/49 and 6-button 18/20/22/24. The comparison
uses UUIDs, parent links and flags; it makes no assumptions about numeric handles.

The contributor describes a separate Bluetooth protocol for settings such
as DPI, battery and plate detection. The recordings omit Bluetooth pairing
and docking. They cannot establish Linux event mappings, safe reconnect
behavior or a supported OpenRazer API. Keep plate selection manual.

Before enabling settings, require an OpenRazer backend that exposes the
Bluetooth transport and its supported capabilities. Before enabling input,
review physical identity independently of the HID tuple, verify Linux
press/release signatures and test disconnect while a mapped button is held.
Settings, device-mode changes and remapping remain disabled for Bluetooth.
