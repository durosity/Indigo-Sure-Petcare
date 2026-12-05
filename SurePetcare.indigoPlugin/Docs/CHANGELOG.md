# Changelog

All notable changes to the Sure Petcare Plugin for Indigo will be documented in this file.

## [2.0.9] - 2026-10-30

### Added
- **Status states on the Sure Petcare Location device**, replacing scripts that
  write "went out at" times into variables:
  - `StatusText` - "In at 09:15", "Out at 14:32", "In yesterday at 09:15",
    "Out on Monday at 22:10" (2-6 days ago) or "Out on 31/01/2026 at 12:30"
  - `StatusTime` - the time they last went in/out (HH:MM)
  - `StatusDay` - "Today", "Yesterday", a weekday name or a date
  Times use the Indigo server's own time zone (no manual BST offset). They
  update on each poll, immediately when you change the Location device, and
  are only written when they change. Unknown values show "Unknown".

## [2.0.8] - 2026-10-12

### Changed
- **Debug logging has separate "Enable Debug Logging" and "Disable Debug Logging"
  menu items** instead of one toggle.

### Fixed
- Turning debug logging off now sets both the plugin's logger level and Indigo's
  log handler level for the plugin (previously only the logger), and the
  confirmation message reports both levels.

## [2.0.7] - 2026-10-12

### Added
- Action and menu item **Clear Pending Changes**: forgets every change the plugin
  is holding for an offline flap (it cannot cancel a request already queued
  inside Sure Petcare).
- New Boolean state `pendingChangeState` on Indoor Only and Cat Flap devices:
  true while a change is waiting for the flap to come online.

## [2.0.6] - 2026-10-12

### Changed
- Device models renamed: "Sure Petcare Pet" is now **Sure Petcare Indoor Only**
  and "Sure Petcare Pet Home" is now **Sure Petcare Location**. Only the display
  names changed; existing devices keep working.

## [2.0.5] - 2026-10-12

### Added
- **Changes requested while a flap is offline are remembered and applied when it
  comes back.** Applies to cat flap lock mode and to a pet's indoor-only setting.
  Sure Petcare accepts such a change for an offline flap but does not apply it,
  and may not keep it queued for long (e.g. a flat battery). The plugin now
  keeps the request (also across Indigo/plugin restarts), and when a poll sees
  the flap online while the setting still differs it sends it again.
- New `pendingChange` state on Pet and Cat Flap devices shows what is waiting.
- Safeguards: it only re-applies after it has seen the flap offline (if the
  setting was changed elsewhere while the flap was online it drops the request
  instead of overriding you); re-sends are at least 2 minutes apart, at most 5;
  a request is forgotten after 14 days. For a pet with several flaps, each flap
  is updated as it comes online.
- A queued indoor-only change is logged as a warning, not an error.

## [2.0.4] - 2026-10-12

### Changed
- When "indoor only" is not applied, the error now includes the request status
  Sure Petcare returned and says the change has not been applied yet (probably
  waiting for an offline flap), rather than suggesting the send failed.

## [2.0.3] - 2026-10-12

### Added
- **Pet Home device.** Each Pet (lock) device now gets a linked relay device,
  named "<pet device name> Home", created automatically in the same folder
  (it is created when the Pet device starts, and again if you delete it).
  On = the pet is at home (Inside), Off = away (Outside). Turning it on or off
  sets the pet's location in Sure Petcare, and it follows changes made by the
  flap or the Sure app. The lock device and its location states are unchanged.
- A warning when you lock or unlock a flap that reports itself offline.

### Fixed
- **"Set to indoor only" reported success when nothing had changed.** Sure
  Petcare answering HTTP 200 only means the request was accepted. The plugin
  now checks the reply and then re-reads the flaps; if the pet's tag still has
  the old profile it logs an error naming the flap, its profile and whether it
  is online, instead of a success message.

## [2.0.3] - 2026-10-12

### Added
- **Pet Home device.** Each Pet (lock) device now gets a linked relay device,
  "<pet device name> Home", created automatically when the Pet device starts
  (in the same folder, no duplicates). On = at home (Inside), Off = away
  (Outside). Turning it on or off sets the pet's location in Sure Petcare, and
  it follows the pet when the flap or the Sure app changes the location. The
  Pet lock device and its location states are unchanged. If you delete a Home
  device it is recreated the next time the Pet device starts.
- A warning when you lock/unlock a flap that Sure Petcare reports as offline.

### Fixed
- **"Indoor only" reported success when nothing had changed.** Sure Petcare
  answering HTTP 200 only means the request was accepted. The plugin now checks
  the reply and then re-reads the flap's tag profile; if the setting did not
  take effect it logs an error naming the flap, its current profile and whether
  it is online, instead of "Set pet ... to indoor only".
- A manual location change now updates the pet's lock device and Home device
  together, and a poll cannot overwrite either while the change is in flight.

## [2.0.2] - 2026-10-10

### Fixed
- **Polling returned stale data.** SurePy caches its main data request unless
  asked to refresh, and the plugin never asked, so pet locations, flap lock
  modes and hub LED changes made after the first fetch were never picked up.
  Every poll now refreshes.
- **Cat flap lock mode, online status and signal strength were never read.**
  The plugin looked for attributes SurePy's `Flap` does not have, so the lock
  mode always showed 0, online always false and signal was never set. They are
  now read from the flap's raw status.
- **"Indoor only" no longer adds a pet to flaps it was never registered on.**
  Only flaps that already know the pet's tag are changed, and no Indigo flap
  device is needed for this to work.
- Pet location "Unknown" is reported as Unknown (0) instead of Outside.
- Last-seen day/time use the server's real time zone instead of an
  approximate British Summer Time rule.
- A poll that gets no usable data logs one warning, not a traceback every cycle.

### Changed
- **All Sure Petcare requests now go through SurePy's public API.** The four
  hand-written HTTP calls (lock mode, tag profile, pet position, hub LED) and
  access to SurePy's private attributes are gone. The hub LED has no SurePy
  helper, so it uses SurePy's authenticated `call()`.
- Writes are retried on transient failures; an expired login is renewed once.
- After a rejected login the plugin waits 5 minutes before trying again.
- **requirements.txt**: SurePy 0.10.0+ needs Python 3.14.2+ (it uses syntax that
  is a SyntaxError on 3.13) but Indigo 2025.2 ships Python 3.13. On Python
  below 3.14 the plugin pins the SurePy commit it already used; on 3.14+ it
  installs SurePy from PyPI automatically. The extra pins on aiohttp, rich etc.
  were removed because SurePy declares its own.
- The hub LED action now offers Off / Dim / Bright. Actions saved with the old
  0-5 scale still work (1 = Bright, 4 = Dim, 2/3 = Dim, 5 = Bright).
- Update frequency is validated (minimum 15 s) and applies without a restart.

### Added
- **Pet Feeder** device: bowl weights, last change, total food weight.
- **Felaqua** device: water remaining and last change.
- `lockModeText` state on cat flaps; curfew mode (4) is shown as "Curfew".
- Toggle support for flaps, pets and the hub.
- Action "Refresh Sure Petcare Now"; menu "Log Raw Sure Petcare Data".
- Startup log shows the SurePy and Python versions.

### Removed
- Debug output that was hard-coded to one pet's name.

_Entries for 1.3.17 to 2.0.1 were never added to this file._

## [1.3.16] - 2026-05-09

### Fixed
- **Debug logging tickbox now actually suppresses debug output.** Two
  problems were silencing it before:
  1. The plugin always set the logger to DEBUG level on startup and never
     re-applied the `Enable debug logging` preference when the config
     dialog was closed, so `self.debugLog(...)` calls and their underlying
     logger were always wide open. Both `self.debug` and the logger level
     are now read from the preference at startup and updated whenever the
     dialog is closed.
  2. Many diagnostic messages (the `>>>` lines, `========== UPDATING ALL
     DEVICES` banners, `RAW API DATA` dumps, `STATUS REQUEST` banners,
     and per-action verbose state-tracking output) were calling
     `self.logger.info(...)` directly, so they bypassed the debug gate
     entirely. These have been demoted to `self.logger.debug(...)` so
     they now respect the tickbox. Genuinely informational lines —
     plugin startup/shutdown, "Set pet X location to Y" confirmations,
     retry warnings, and connection notices — remain at INFO.

## [1.1.0] - 2024-11-21

### Added
- **Automatic dependency management** for Indigo 2024.2.0+ (API 3.4)
- Dependencies now install automatically when plugin is loaded
- No manual pip installation required
- Better error messages when dependencies are missing
- Dependency availability checking on startup
- MinimumIndigoVersion set to 2024.2.0

### Changed
- Updated ServerApiVersion to 3.4 to support automatic dependency management
- Moved requirements.txt to proper location (Contents/Server Plugin/)
- Enhanced requirements.txt with version constraints and comments
- **Simplified all documentation** - removed manual pip installation instructions
- Improved plugin initialization error handling
- Set minimum Indigo version requirement to 2024.2.0

### Removed
- Manual pip installation instructions (no longer needed)
- Legacy Indigo version support (pre-2024.2.0)
- Complex installation procedures

### Technical
- Plugin now gracefully handles missing dependencies
- Added SUREPY_AVAILABLE flag to check library status
- Enhanced logging for dependency-related issues

## [1.0.0] - 2024-11-21

### Added
- Initial release of Sure Petcare plugin for Indigo Domotics
- Account device for storing Sure Petcare credentials
- Hub device support with:
  - Online status monitoring
  - LED brightness control (0-5)
- Cat Flap device support (Microchip Cat Flap Connect) with:
  - Lock/unlock functionality
  - Multiple lock modes (unlocked, locked in, locked out, locked both ways)
  - Battery level monitoring
  - Signal strength monitoring
  - Online status
- Pet device support with:
  - Location tracking (inside/outside)
  - Indoor only restriction (lock state)
  - Last seen timestamp
  - Manual location setting
  - Location toggle functionality
- Action groups for all device types
- Standard Indigo lock/unlock integration for flaps and pets
- Automatic device state updates (configurable frequency)
- Debug logging support

### Features
- Integration with SurePy library for Sure Petcare API access
- Asynchronous API communication
- Batch state updates for efficiency
- Proper error handling and logging
- Visual state indicators (lock icons, sensor icons)

### Notes
- Currently supports Sure Microchip Cat Flap Connect only
- Other device types (feeders, water fountains) planned for future releases
- Requires SurePy library installation
- Cloud-based API (no local network access)

## Future Enhancements

### Planned for 1.1.0
- Support for Pet Feeder Connect
- Support for Felaqua water fountain
- Curfew mode configuration
- Historical data and events access
- Notification retrieval

### Planned for 1.2.0
- Support for other flap/door types
- Enhanced pet tracking features
- Custom refresh intervals per device
- Webhook support for real-time updates

### Under Consideration
- Support for multiple households
- Extended battery life predictions
- Movement pattern analysis
- Integration with other pet care plugins
