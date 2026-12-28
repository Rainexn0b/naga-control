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
this command.** There is no background task or GUI integration.

| Exit | Meaning |
| --- | --- |
| 0 | One Bluetooth HID metadata candidate. Identity and device support remain unverified. |
| 1 | No matching entry in the HID bus index at scan time. This says nothing about pairing or power. |
| 2 | Multiple candidate entries. The script stops without choosing one. |
| 3 | Inconclusive: the metadata is missing, unreadable, inconsistent or changed during the scan. |
| 64 | Invalid arguments. The script accepts no names, addresses or paths. |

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
