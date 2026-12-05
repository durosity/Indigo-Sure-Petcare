# Sure Petcare Plugin for Indigo Domotics

This plugin enables control of Sure Petcare devices (cat flaps, hubs, and pets) through Indigo Domotics using the SurePy library.

## Features

### Supported Devices

1. **Account Device**: Stores your Sure Petcare login credentials
2. **Hub Device**: Monitors hub status and controls LED brightness
3. **Cat Flap Device** (Microchip Cat Flap Connect): Lock/unlock with multiple modes
4. **Pet Device**: Tracks pet location and indoor/outdoor status

### Capabilities

#### Hub
- Monitor online status
- View and set LED brightness (0-5)

#### Cat Flap
- View online status
- Monitor battery level
- View signal strength
- Lock modes:
  - **Unlocked (0)**: Cats can enter and exit freely
  - **Locked In Only (1)**: Cats can enter but not exit
  - **Locked Out Only (2)**: Cats can exit but not enter (prevents outdoor access)
  - **Locked Both Ways (3)**: Completely locked

#### Pet
- Track current location (Inside/Outside)
- View last seen timestamp
- Set "Indoor Only" restriction (lock = pet cannot go outside)
- Manually set pet location
- Toggle location between inside/outside

## Installation

### Prerequisites

1. **Indigo Domotics 2024.2.0 or later** (includes API 3.4)
2. Python 3 (included with Indigo)
3. Sure Petcare account with registered devices

### Install Plugin

1. Download or clone this repository
2. Double-click the `SurePetcare.indigoPlugin` package
3. Indigo will automatically:
   - Install the plugin
   - Download and install SurePy library
   - Install all required dependencies (aiohttp, async-timeout, etc.)

**Note**: First-time installation takes 1-2 minutes as dependencies download automatically in the background.

## Configuration

### Step 1: Create an Account Device

1. In Indigo, go to **Devices** → **New...**
2. Type: **Sure Petcare Plugin**
3. Model: **Sure Petcare Account**
4. Enter your Sure Petcare email and password
5. The device will show "Authenticated" when successfully connected

### Step 2: Create Hub Devices

1. Create a new device
2. Model: **Sure Petcare Hub**
3. Select your Account Device
4. Select the hub from the dropdown (populated from your account)

### Step 3: Create Cat Flap Devices

1. Create a new device
2. Model: **Sure Microchip Cat Flap**
3. Select your Account Device
4. Select the cat flap from the dropdown

The flap device appears as a lock in Indigo:
- **Unlocked** = Flap is open (unlocked mode)
- **Locked** = Flap is in "Locked Out Only" mode (prevents cats from going outside)

### Step 4: Create Pet Devices

1. Create a new device
2. Model: **Sure Petcare Indoor Only**
3. Select your Account Device
4. Select the pet from the dropdown

The pet device appears as a lock in Indigo:
- **Unlocked** = Pet can go outside
- **Locked** = Pet is restricted to indoor only

## Usage

### Hub Actions

**Set LED Brightness**
- Action: "Set Hub LED Brightness"
- Options: Off, Low (1-5), High

### Cat Flap Actions

**Set Lock Mode**
- Action: "Set Cat Flap Lock Mode"
- Options:
  - Unlocked (Both Ways)
  - Locked In Only (Can Enter, Not Exit)
  - Locked Out Only (Can Exit, Not Enter) - **Default for "Lock" action**
  - Locked Both Ways

**Quick Actions**
- "Unlock Cat Flap" - Sets to unlocked mode
- "Lock Cat Flap (Outgoing Only)" - Prevents cats from going outside

**Using Standard Lock/Unlock**
- Lock device → Sets to "Locked Out Only" mode
- Unlock device → Sets to unlocked mode

### Pet Actions

**Set Location**
- "Set Pet Location: Inside" - Manually mark pet as inside
- "Set Pet Location: Outside" - Manually mark pet as outside
- "Toggle Pet Location" - Switch between inside/outside

**Indoor Only Control**
- "Set Pet Indoor Only" - Restrict pet to indoors (locked state)
- "Allow Pet Outside" - Remove restriction (unlocked state)

**Using Standard Lock/Unlock**
- Lock device → Sets pet to indoor only
- Unlock device → Allows pet to go outside

### Device States

All devices expose their states which can be used in triggers and conditions:

#### Hub States
- `online` - Boolean, hub online status
- `ledMode` - String ("None", "Dim" or "Bright")
- `brightnessLevel` - Integer (0, 50 or 100), the LED mode as a dimmer level
- `onOffState` - Boolean, LED on/off

#### Cat Flap States
- `lockMode` - Integer (0-4), current lock mode (0 unlocked, 1 locked in, 2 locked out, 3 both ways, 4 curfew)
- `lockModeText` - String, name of the lock mode
- `online` - Boolean, flap online status
- `batteryLevel` - Number, battery percentage
- `signalStrength` - Number, signal value reported by Sure Petcare
- `onOffState` - Boolean (true = locked, false = unlocked)
- `pendingChange` - String, set while a change is waiting for the flap to come online
- `pendingChangeState` - Boolean, true while a change is waiting

#### Pet States
- `location` - Integer (1 = Inside, 2 = Outside, 0 = Unknown)
- `locationText` - String ("Inside", "Outside" or "Unknown")
- `indoorOnly` - Boolean, indoor only restriction
- `lastSeen` - String, ISO timestamp of the last position change
- `lastSeenDay` / `lastSeenTime` - Strings in the Indigo server's time zone
- `onOffState` - Boolean (true = indoor only, false = can go outside)
- `pendingChange` - String, set while a change is waiting for a flap to come online
- `pendingChangeState` - Boolean, true while a change is waiting

#### Pet Home Device States
- `onOffState` - Boolean (true = at home / Inside, false = away / Outside). Turn on/off to set the pet's location.

#### Pet Home Device (relay)
- `onOffState` - Boolean (true = at home / Inside, false = away / Outside). Turning it on or off sets the pet's location.
- `StatusText` - e.g. "In at 09:15", "Out yesterday at 22:10", "Out on Monday at 22:10", "Out on 31/01/2026 at 12:30"
- `StatusTime` - time (HH:MM) they last went in/out
- `StatusDay` - "Today", "Yesterday", a weekday name or a date

#### Pet Feeder States
- `online`, `batteryLevel`, `signalStrength`
- `bowlCount`, `totalWeight` (g), `bowl1Weight`, `bowl1Change`, `bowl2Weight`, `bowl2Change` (g)
- sensor value = total food weight in grams

#### Felaqua States
- `online`, `batteryLevel`, `signalStrength`
- `waterRemaining` (ml), `waterChange` (ml, last change)
- sensor value = water remaining in ml

## Automation Examples

### Example 1: Lock cat flap at night
```
Trigger: Time is 10:00 PM
Actions:
  - Set Cat Flap Lock Mode to "Locked Out Only"
  
Trigger: Time is 6:00 AM
Actions:
  - Set Cat Flap Lock Mode to "Unlocked"
```

### Example 2: Alert when pet hasn't been seen
```
Trigger: Pet device state "lastSeen" hasn't changed in 12 hours
Actions:
  - Send notification "Cat hasn't been seen in 12 hours"
```

### Example 3: Dim hub lights at night
```
Trigger: Time is 11:00 PM
Actions:
  - Set Hub LED Brightness to "Low (1)"
```

### Example 4: Lock pet indoors when away
```
Trigger: Security system armed (away mode)
Actions:
  - Set Pet Indoor Only (locks pet device)
  - Set Cat Flap Lock Mode to "Locked Out Only"
```

## Plugin Settings

- **Update Frequency**: How often (in seconds) to poll the Sure Petcare API for updates (default: 60)
- **Enable debug logging**: Show detailed debug information in the Indigo log

## Device Status Display

### Cat Flap
The device will show a lock icon:
- 🔓 Unlocked when in unlocked or locked-in modes
- 🔒 Locked when in locked-out or locked-all modes

### Pet
The device will show:
- Location text ("Inside" or "Outside") as the main display
- 🔓 Unlocked icon when pet can go outside
- 🔒 Locked icon when pet is indoor only

## Troubleshooting

### Authentication Failed
- Verify your email and password are correct
- Check that you can log into the Sure Petcare app/website
- Ensure you have an active Sure Petcare account

### Devices Not Appearing in Dropdown
- Ensure the Account device is created and authenticated first
- Check the Indigo log for error messages
- Try clicking "Reload" in the device configuration dialog

### Updates Not Working
- Check your internet connection
- Verify the hub is online in the Sure Petcare app
- Check the plugin log for API errors
- Ensure the SurePy library is properly installed

### Device States Not Updating
- Increase the update frequency in plugin settings if needed
- Check that devices are online in the Sure Petcare app
- Review the Indigo log for communication errors

## API Rate Limits

The Sure Petcare API may have rate limits. The default update frequency of 60 seconds should be safe for most installations (minimum 15). Each poll makes a couple of requests however many devices you have.

## Support & Contributions

This plugin uses the SurePy library by @benleb:
- SurePy GitHub: https://github.com/benleb/surepy

## License

This plugin is provided as-is. Please ensure compliance with Sure Petcare's terms of service when using their API.

## Notes

- Only the Sure Microchip Cat Flap Connect is currently supported
- Other Sure Petcare devices (pet feeders, water fountains, other flap types) can be added later
- The plugin uses the Sure Petcare cloud API - local network access is not available
- Lock state for cat flaps: When you "lock" a flap device, it sets it to "Locked Out Only" mode, which prevents cats from going outside but allows them to return home

## Version History

### 2.0.3 / 2.0.2
See [CHANGELOG](CHANGELOG.md).

### 1.0.0
- Initial release
- Support for account authentication
- Hub device with LED control
- Cat flap device with full lock mode control
- Pet device with location tracking and indoor/outdoor restrictions
