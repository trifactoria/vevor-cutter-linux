---
id: 2026-12-28-pnc-phone-tailnet
status: implemented
topic: print-and-cut phone access and cut safety
prs: [3]
---

# vevor-pnc reaches the phone through tailscale serve, and a cut needs a registration from the same session

## Decision

`vevor-pnc` keeps listening on 127.0.0.1 only. A systemd user unit
(`vevor-pnc.service`, port 3170, started at login) runs it with
`--allow-host <tailnet name>`, and `tailscale serve --https=8460` proxies the
tailnet to it. The server answers only requests whose Host names localhost or
an allowed name, and a POST with an Origin must name one too.
`scripts/install-pnc-phone.sh` sets it all up and refuses a tailscale port
already shared to something else.

`Session.cut` refuses unless every mark the mode needs was set with Set mark
since the job was loaded (`registered_marks`), and refuses a cut whose
`expect` (the job and paper the confirm dialog named) is not the loaded job.
Vinyl jobs have no marks and are exempt. The page shows a stop bar fixed at
the bottom of every view while the cutter is busy, and a "Cutter not
connected" banner from a sysfs-only USB presence check.

## Why

- The user stands at the cutter anyway (no optical eye) and wants the phone
  as the screen and controller. Localhost + tailscale serve + a Host
  allow-list is a known pattern for local pages on a phone.
- Binding to 0.0.0.0 or using funnel would put a blade on the network.
- With two screens (phone and desktop) on one session, one may load another
  job while the other is about to cut: `expect` catches that.
- The marks were already per session in practice. `registered_marks` makes
  that a rule that a future "restore marks" feature can't break without a
  failing test.

## Rejected

- Login or tokens on the page: the tailnet is the login, as for the other
  phone pages.
- Polling pyusb for presence: sysfs is enough and never touches the device
  while another program holds it.
- Requiring the arrow check before vinyl cuts: it would change how existing
  vinyl jobs work.
