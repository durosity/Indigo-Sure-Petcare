# Indigo-Sure-Petcare

An [Indigo Domotics](https://www.indigodomo.com/) plugin for monitoring and controlling Sure Petcare devices — Hubs, Microchip Cat Flap Connects, pets, Pet Feeders and Felaqua water bowls — using the [SurePy](https://github.com/benleb/surepy) library.

Built and maintained by [Durosity](https://github.com/durosity).

**Current version: 2.0.10** — see the [Changelog](SurePetcare.indigoPlugin/Docs/CHANGELOG.md).

## Features

**Hub**
- Online status monitoring
- LED brightness control (Off / Dim / Bright), exposed as an Indigo dimmer so it can be driven from action groups, control pages or HomeKit

**Microchip Cat Flap Connect**
- Lock mode control: Unlocked, Locked In Only, Locked Out Only, Locked Both Ways (curfew mode is shown as "Curfew")
- Configurable mapping for the Indigo Lock/Unlock buttons
- Battery level, signal strength and online status, plus a `lockModeText` state
- Exposed as an Indigo relay with `IsLockSubType` so it appears as a lock in HomeKit

**Pets — Indoor Only device**
- Indoor-only restriction as an Indigo relay lock (`onOffState` follows the restriction, so HomeKit shows the right lock icon)
- Only flaps that already know the pet's tag are changed

**Pets — Location device**
- Created automatically alongside each Indoor Only device. On = home (Inside), Off = away (Outside)
- Turning it on/off sets the pet's location in Sure Petcare; it follows changes made by the flap or the Sure app
- Status states: `StatusText` ("In at 09:15", "Out yesterday at 22:10"…), `StatusTime` and `StatusDay`, using the Indigo server's own time zone

**Pet Feeder and Felaqua**
- Feeder: weight of each bowl, last change and total food weight
- Felaqua: water remaining and last change

**Offline flaps**
- Lock mode and indoor-only changes requested while a flap is offline are remembered (across restarts) and re-applied when the flap comes back online. A `pendingChange` state shows what's waiting, and **Clear Pending Changes** forgets them.

## Requirements

- Indigo Domotics **2024.2.0 or later** (API 3.4 is required for automatic dependency installation)
- A Sure Petcare account with at least one registered device
- Internet connection — the Sure Petcare API is cloud-only

Python dependencies are installed automatically by Indigo from `requirements.txt` on first load. SurePy 0.10.0+ needs Python 3.14.2+, so on Python 3.13 (Indigo 2025.2) a known-good SurePy commit is pinned; on 3.14+ the PyPI release is used.

## Installation

1. Download `SurePetcare.indigoPlugin.zip` from the [Releases](https://github.com/durosity/Indigo-Sure-Petcare/releases) page and unzip it
2. Double-click `SurePetcare.indigoPlugin` to install
3. Enable the plugin and allow 1–2 minutes for the dependencies to install on first run
4. Create an **Account** device with your Sure Petcare email and password
5. Add **Hub**, **Cat Flap**, **Indoor Only**, **Pet Feeder** and **Felaqua** devices as needed

Upgrading from 1.3.x: existing devices keep working. The "Pet" and "Pet Home" models were renamed to **Indoor Only** and **Location** (display names only).

More detail: [Quick Start](SurePetcare.indigoPlugin/Docs/INSTALL.md) · [Full documentation](SurePetcare.indigoPlugin/Docs/README.md) · [Example automations](SurePetcare.indigoPlugin/Docs/EXAMPLES.md)

## Actions and Menu Items

- Set Hub LED Brightness (Off / Dim / Bright — old 0–5 actions still work)
- Set Cat Flap Lock Mode
- Set Pet Location: Inside / Outside / Toggle
- Set Pet Indoor Only / Allow Outdoor / Toggle
- Refresh Sure Petcare Now
- Clear Pending Changes
- Menu: Log Raw Sure Petcare Data, Enable / Disable Debug Logging

## Limitations

- Single household only
- Polling only (minimum 15 seconds) — no push support from Sure Petcare
- Sure Petcare may not keep a queued change for an offline flap for long; the plugin re-sends it, but gives up after 14 days

## Contributing

Issues and PRs welcome. The codebase is a single `plugin.py` with the usual Indigo XML descriptors alongside it.

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgements

- [benleb/surepy](https://github.com/benleb/surepy) — the underlying Sure Petcare API library
- The Indigo Domotics community
