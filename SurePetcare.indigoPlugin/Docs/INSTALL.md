# Sure Petcare Plugin - Quick Installation Guide

## Quick Start (2 Minutes!) 🚀

### 1. Install Plugin

Simply double-click `SurePetcare.indigoPlugin`

Indigo will automatically:
- Install the plugin
- Download and install the SurePy library and its dependencies (listed in `requirements.txt`)

**First-time installation takes 1-2 minutes** as dependencies download in the background.

Watch the Indigo Event Log to see the installation progress.

---

### 2. Create Devices

#### Step 1: Account Device (Required First)
1. Devices → New...
2. Type: **Sure Petcare Plugin**
3. Model: **Sure Petcare Account**
4. Enter your Sure Petcare email and password
5. Click Save

Wait for the device to show "Authenticated: true"

#### Step 2: Hub (Optional)
1. Devices → New...
2. Type: **Sure Petcare Plugin**
3. Model: **Sure Petcare Hub**
4. Select your Account device
5. Select your hub from the dropdown
6. Click Save

#### Step 3: Cat Flap (Main Device)
1. Devices → New...
2. Type: **Sure Petcare Plugin**
3. Model: **Sure Microchip Cat Flap**
4. Select your Account device
5. Select your cat flap from the dropdown
6. Click Save

**Note**: The cat flap appears as a lock device in Indigo
- Lock = Prevents cats from going outside (but they can come in)
- Unlock = Cats can go in and out freely

#### Optional: Feeder and Felaqua
Create a **Sure Pet Feeder** or **Sure Felaqua Water Bowl** device the same way (Account device, then pick the device). They appear as sensors: the value is the food weight in grams / water remaining in ml.

#### Step 4: Pets
1. Devices → New...
2. Type: **Sure Petcare Plugin**
3. Model: **Sure Petcare Indoor Only**
4. Select your Account device
5. Select your pet from the dropdown
6. Click Save
7. Repeat for each pet

**Note**: A **Sure Petcare Location** device (on = home, off = away) is created automatically next to each Indoor Only device.

**Note**: Pet devices also appear as locks
- Lock = Pet is restricted to indoors only
- Unlock = Pet can go outside

### 3. Test It Out

Try these actions:

**Lock Cat Flap (Prevent Going Outside)**
1. Control Pages → Your Cat Flap device
2. Click "Lock", or use the action "Set Cat Flap Lock Mode"

**Set Hub LED Brightness**
1. Actions → "Set Hub LED Brightness"
2. Select your hub device
3. Choose Off, Dim or Bright

**Set Pet Location**
1. Actions → "Set Pet Location: Inside"
2. Select your pet device

### 4. Create Automations (Optional)

Example: Lock flap at night
```
Schedule:
  Time: 10:00 PM
  Actions:
    - Execute Action: Lock Cat Flap (Outgoing Only)
    - Device: [Your Cat Flap]

Schedule:
  Time: 6:00 AM
  Actions:
    - Execute Action: Unlock Cat Flap
    - Device: [Your Cat Flap]
```

## Troubleshooting

### "No devices found in dropdown"
- Make sure Account device is created first
- Wait 10 seconds after creating Account device
- Click "Reload" on the device configuration screen

### "Authentication failed"
- Verify email/password in Sure Petcare app
- Check internet connection
- Look at Indigo Event Log for error messages

### "The SurePy library could not be loaded"
- Wait for the first-start install to finish (needs internet), then restart the plugin
- If the log mentions a SyntaxError, reinstall the plugin so `requirements.txt` is processed again

### "States not updating"
- Check device is online in Sure Petcare app
- Plugin updates every 60 seconds by default
- Check Plugin → Configure for update frequency

## Need More Help?

See the full README.md for:
- Complete feature list
- All available actions
- Device state descriptions
- Advanced automation examples
- Troubleshooting guide

## Important Notes

✅ **DO**: Create the Account device first before any other devices

✅ **DO**: Wait for "Authenticated: true" before creating other devices

✅ **DO**: Use standard Lock/Unlock for quick control of flaps and pets

⚠️ **NOTE**: "Lock" on cat flap = Prevents going outside but allows coming in

⚠️ **NOTE**: "Lock" on pet = Sets pet to indoor only restriction

⚠️ **NOTE**: Updates occur every 60 seconds by default (configurable)
