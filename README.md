# SurePetcare-Indigo

An [Indigo Domotics](https://www.indigodomo.com/) plugin for monitoring and controlling Sure Petcare devices — Hubs, Microchip Cat Flap Connects, and pets — using the [SurePy](https://github.com/benleb/surepy) library.

Built and maintained by [Durosity](https://github.com/Durosity).

## Features

**Hub**
- Online status monitoring
- LED brightness control (None / Dim / Bright), exposed as an Indigo dimmer so it can be driven from action groups, control pages, or HomeKit

**Microchip Cat Flap Connect**
- Lock mode control with four states: Unlocked (both ways), Locked In Only, Locked Out Only, Locked Both Ways
- Configurable mapping for the Indigo Lock/Unlock buttons — pick which mode each one applies
- Battery level and signal strength
- Online status
- Exposed as an Indigo relay with `IsLockSubType` so it appears as a lock in HomeKit

**Pets**
- Current location (Inside / Outside) with both numeric and text states
- Indoor-only restriction, enforced by writing tag permissions to all flaps on the account
- Last seen time, with day formatting (Today / Yesterday / weekday name / date) and BST/GMT handling
- Manual location override (Inside / Outside / Toggle) for when the flap missed an event
- Exposed as an Indigo relay lock — `onOffState` follows the indoor-only restriction so it shows the right lock icon in HomeKit

## Requirements

- Indigo Domotics **2024.2.0 or later** (API 3.4 is required for automatic dependency installation)
- A Sure Petcare account with at least one registered device
- Internet connection — the Sure Petcare API is cloud-only, there is no local fallback

Python dependencies (SurePy, aiohttp, etc.) are listed in `requirements.txt` and installed automatically by Indigo on first load. No manual `pip` setup needed.

## Installation

1. Download the latest `SurePetcare.indigoPlugin` from the [Releases](https://github.com/Durosity/SurePetcare-Indigo/releases) page
2. Double-click to install
3. Enable the plugin in Indigo and wait ~1–2 minutes for the dependencies to install on first run
4. Create an **Account** device with your Sure Petcare email and password
5. Add **Hub**, **Cat Flap**, and **Pet** devices as needed — each has a "Refresh Device List" button that pulls the current device list from your account

## Plugin Config

| Setting | Default | Notes |
|---|---|---|
| Update Frequency (seconds) | 60 | How often to poll the Sure Petcare API |
| Enable debug logging | off | Toggleable from the Plugin menu too |

## Devices

| Device | Indigo Type | Why |
|---|---|---|
| Sure Petcare Account | custom | Stores credentials, exposes `authenticated` state |
| Sure Petcare Hub | dimmer | LED brightness maps cleanly to a dimmer |
| Sure Microchip Cat Flap | relay (`IsLockSubType`) | Surfaces as a lock in HomeKit |
| Sure Petcare Pet | relay (`IsLockSubType`) | Indoor-only restriction surfaces as a lock |

## Actions

- **Set Hub LED Brightness** — pick from a 0–5 menu
- **Set Cat Flap Lock Mode** — pick any of the four lock modes directly
- **Set Pet Location: Inside / Outside / Toggle** — manual location override
- **Set Pet Allow Indoor Only / Allow Outdoor / Toggle** — restriction control

The standard Indigo Lock / Unlock buttons also work on cat flaps and pets, using the configured mode mapping for flaps and indoor-only for pets.

## Behaviour Notes

- **Optimistic state updates.** When you change a lock mode, hub brightness, or pet restriction, Indigo state is updated immediately and the API call runs on a background thread. A short suppression window (10s for hubs, 60s for pet locations) stops a stale poll from overwriting the change before the API has caught up.
- **Retries.** Hub LED and flap lock writes retry up to 2 times on 504 Gateway Timeout, with a 2-second backoff. Flap writes also have a 30-second total timeout per attempt.
- **Indoor-only is per-flap.** Sure Petcare enforces indoor-only on the flap, not the pet — the plugin writes profile `3` (in-only) on every flap on the account when you lock a pet. If there are no flap devices configured in Indigo, the action logs a warning and does nothing.

## Limitations

- Only Microchip Cat Flap Connect is supported. Feeders, water fountains, and other flap models are not implemented yet.
- Single household only.
- No webhook / push support — state changes are picked up on the next poll.

## Contributing

Issues and PRs welcome. The codebase is a single `plugin.py` with the usual Indigo XML descriptors alongside it. Please keep version bumps to 0.0.1 increments and stick to `<Name>` tags in XML.

## License

MIT — see [LICENSE](LICENSE).

## Acknowledgements

- [benleb/surepy](https://github.com/benleb/surepy) — the underlying Sure Petcare API library
- The Indigo Domotics community
