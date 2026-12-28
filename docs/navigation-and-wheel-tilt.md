# Back, Forward and wheel tilt

`mouse_button` actions now send the standard Linux navigation buttons:
`back` sends `BTN_SIDE` (275) and `forward` sends `BTN_EXTRA` (276).
This applies to existing bindings too, including remapped DPI buttons.

Fresh defaults match the HyperSpeed two-button plate: **front = Forward,
rear = Back**. Saved profiles keep their assignments, including the old
front = Back, rear = Forward order. To change it, open **Buttons** and set
**Side front** to `mouse_button` → `forward` and **Side rear** to
`mouse_button` → `back`, then apply. Setting both to `passthrough` also
keeps the plate's native order.

In software mode, wheel tilt on `passthrough` now scrolls horizontally in
apps that support it. The driver reports F15/F16; the service converts each
press and physical repeat to one left/right step on the pointer's supported
horizontal wheel axes. A release sends no extra step. If the pointer exposes
neither axis, the original key events pass through. Explicit assignments and
`disabled` still take precedence.
