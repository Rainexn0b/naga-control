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

## Evidence and remaining work

The OpenRazer `6af8abdc` driver registers the two USB transports. Its
`00E8` wireless ID refers to the receiver. The Bluetooth record cannot be
substituted for that receiver.

The [community captures for OpenRazer PR #2904](https://github.com/openrazer/openrazer/pull/2904#issuecomment-8138160402)
report the same `068E:00E9` tuple on Windows 11 with Synapse 4.0.896 and
firmware 1.1.0.0. On 2026-12-28 we checked all 20 entries in the archive's
checksum manifest and confirmed Bluetooth LE writes and notifications in
each of the four recordings (body and 2-, 6- and 12-button plates). Archive
SHA-256: `d51e6d3912468761b529ee7f7411f9531fb2ad6ad38136232d9ed9ce35fda2ab`.

The contributor describes a separate Bluetooth protocol for settings such
as DPI, battery and plate detection. The recordings omit Bluetooth pairing
and docking. They cannot establish Linux event mappings, safe reconnect
behavior or a supported OpenRazer API. Keep plate selection manual.

Before enabling settings, require an OpenRazer backend that exposes the
Bluetooth transport and its supported capabilities. Before enabling input,
review physical identity independently of the HID tuple, verify Linux
press/release signatures and test disconnect while a mapped button is held.
Settings, device-mode changes and remapping remain disabled for Bluetooth.
