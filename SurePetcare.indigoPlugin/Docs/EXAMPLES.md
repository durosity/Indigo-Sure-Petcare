# Example Automation Scripts

This document contains example automation scripts and ideas for the Sure Petcare plugin.

## Basic Automations

### 1. Nightly Cat Curfew

Lock the cat flap at night to keep cats inside, unlock in the morning.

**Schedule 1: Evening Lockdown**
```
Name: Lock Cat Flap at Night
Trigger: Time is 10:00 PM
Conditions: None
Actions:
  - Execute Action: "Lock Cat Flap (Outgoing Only)"
  - Device: [Your Cat Flap Device]
```

**Schedule 2: Morning Unlock**
```
Name: Unlock Cat Flap in Morning
Trigger: Time is 6:00 AM
Conditions: None
Actions:
  - Execute Action: "Unlock Cat Flap (Both Ways)"
  - Device: [Your Cat Flap Device]
```

### 2. Dim Hub Lights at Night

Reduce LED brightness during nighttime hours.

**Schedule 1: Dim for Evening**
```
Name: Dim Hub LEDs at Night
Trigger: Time is 10:00 PM
Conditions: None
Actions:
  - Execute Action: "Set Hub LED Brightness"
  - Device: [Your Hub Device]
  - Brightness: Low (1)
```

**Schedule 2: Restore Brightness**
```
Name: Restore Hub LEDs in Morning
Trigger: Time is 7:00 AM
Conditions: None
Actions:
  - Execute Action: "Set Hub LED Brightness"
  - Device: [Your Hub Device]
  - Brightness: Medium-High (4)
```

### 3. Pet Location Alerts

Get notified when your pet goes outside or comes inside.

**Trigger: Pet Goes Outside**
```
Name: Alert When Cat Goes Outside
Trigger: Device State Changed
  - Device: [Your Pet Device]
  - State: locationText
  - becomes: "Outside"
Conditions: None
Actions:
  - Send Email/Notification: "Fluffy has gone outside"
```

**Trigger: Pet Comes Inside**
```
Name: Alert When Cat Comes Inside
Trigger: Device State Changed
  - Device: [Your Pet Device]
  - State: locationText
  - becomes: "Inside"
Conditions: None
Actions:
  - Send Email/Notification: "Fluffy is back inside"
```

## Advanced Automations

### 4. Security Integration

Lock down when you leave home, unlock when you return.

**Trigger: Leaving Home**
```
Name: Pet Security - Away Mode
Trigger: Device State Changed
  - Device: [Your Security System]
  - State: armed
  - becomes: True (or "Away")
Conditions: None
Actions:
  - Execute Action: "Set Cat Flap Lock Mode"
    - Device: [Your Cat Flap Device]
    - Mode: Locked Out Only
  - Execute Action: "Set Pet Indoor Only"
    - Device: [Each Pet Device]
```

**Trigger: Returning Home**
```
Name: Pet Security - Home Mode
Trigger: Device State Changed
  - Device: [Your Security System]
  - State: armed
  - becomes: False (or "Home")
Conditions: None
Actions:
  - Execute Action: "Set Cat Flap Lock Mode"
    - Device: [Your Cat Flap Device]
    - Mode: Unlocked
  - Execute Action: "Allow Pet Outside"
    - Device: [Each Pet Device]
```

### 5. Weather-Based Control

Lock the flap during bad weather.

**Trigger: Heavy Rain Detected**
```
Name: Lock Flap During Rain
Trigger: Device State Changed
  - Device: [Weather Station]
  - State: conditions
  - becomes: "Heavy Rain"
Conditions: None
Actions:
  - Execute Action: "Lock Cat Flap (Outgoing Only)"
  - Device: [Your Cat Flap Device]
  - Send Notification: "Cat flap locked due to heavy rain"
```

**Trigger: Rain Stops**
```
Name: Unlock Flap When Rain Stops
Trigger: Device State Changed
  - Device: [Weather Station]
  - State: conditions
  - does not contain: "Rain"
Conditions:
  - Time between 6:00 AM and 10:00 PM
Actions:
  - Execute Action: "Unlock Cat Flap (Both Ways)"
  - Device: [Your Cat Flap Device]
```

### 6. Feeding Time Routine

Encourage cats to come inside for feeding time.

**Schedule: Feeding Time**
```
Name: Feeding Time - Call Cats Inside
Trigger: Time is 7:00 AM (or 6:00 PM for dinner)
Conditions: None
Actions:
  1. Execute Action: "Set Cat Flap Lock Mode"
     - Device: [Your Cat Flap Device]
     - Mode: Locked In Only (cats can enter but not leave)
  
  2. Wait 30 minutes
  
  3. Execute Action: "Unlock Cat Flap (Both Ways)"
     - Device: [Your Cat Flap Device]
```

### 7. Missing Pet Alert

Alert if a pet hasn't been seen in a while.

**Trigger: Pet Not Seen**
```
Name: Missing Pet Alert
Trigger: Device State Hasn't Changed
  - Device: [Your Pet Device]
  - State: lastSeen
  - For: 12 hours
Conditions:
  - [Pet Device] locationText is "Outside"
Actions:
  - Send Email: "Warning: [Pet Name] has been outside for 12 hours"
  - Send Push Notification
  - Execute Action: "Set Hub LED Brightness"
    - Device: [Your Hub Device]
    - Brightness: High (5) [to help locate hub/flap]
```

### 8. Multi-Pet Management

Different rules for different pets based on their behavior.

**For Indoor-Only Cats**
```
Name: Ensure Indoor Cat Stays Inside
Trigger: Device State Changed
  - Device: [Indoor Cat Device]
  - State: location
  - becomes: 2 (Outside)
Conditions: None
Actions:
  - Send Alert: "WARNING: Indoor cat [Name] detected outside!"
  - Execute Action: "Set Pet Indoor Only"
    - Device: [Indoor Cat Device]
  - Execute Action: "Set Cat Flap Lock Mode"
    - Device: [Your Cat Flap Device]
    - Mode: Locked Both Ways (prevent further movement)
```

**For Outdoor Cats**
```
Name: Outdoor Cat Evening Check
Trigger: Time is 11:00 PM
Conditions:
  - [Outdoor Cat Device] locationText is "Outside"
Actions:
  - Send Notification: "[Cat Name] is still outside at 11 PM"
  - Execute Action: "Set Hub LED Brightness"
    - Device: [Your Hub Device]
    - Brightness: High (5)
```

## Complex Python Script Examples

### 9. Multiple Pet Status Report

Create a daily report of all pet activity.

```python
# Python Script: Daily Pet Report

import indigo

# Get all pet devices
pet_devices = [dev for dev in indigo.devices.iter() if dev.pluginId == "com.example.indigoplugin.surepetcare" and dev.deviceTypeId == "petDevice"]

report = "Daily Pet Report\n" + "="*50 + "\n\n"

for pet in pet_devices:
    name = pet.name
    location = pet.states.get('locationText', 'Unknown')
    last_seen = pet.states.get('lastSeen', 'Never')
    indoor_only = pet.states.get('indoorOnly', False)
    
    report += f"{name}:\n"
    report += f"  Location: {location}\n"
    report += f"  Last Seen: {last_seen}\n"
    report += f"  Indoor Only: {'Yes' if indoor_only else 'No'}\n\n"

# Send via email or log
indigo.server.log(report)
# Or: indigo.server.sendEmailTo("you@example.com", subject="Daily Pet Report", body=report)
```

### 10. Smart Flap Control Based on Multiple Conditions

```python
# Python Script: Smart Flap Control

import indigo
import datetime

# Get devices
flap = indigo.devices[123456]  # Replace with your flap device ID
weather = indigo.devices[789012]  # Replace with your weather device ID

# Get conditions
current_hour = datetime.datetime.now().hour
is_nighttime = current_hour < 6 or current_hour >= 22
is_raining = "rain" in weather.states.get('conditions', '').lower()
temperature = float(weather.states.get('temperature', 50))
is_cold = temperature < 40

# Determine lock mode
if is_nighttime:
    lock_mode = 1  # Locked in only
elif is_raining or is_cold:
    lock_mode = 1  # Locked in only
else:
    lock_mode = 0  # Unlocked

# Execute action
indigo.device.statusRequest(flap)
if flap.states.get('lockMode', -1) != lock_mode:
    indigo.actionGroup.execute(123)  # Replace with your action group ID
    indigo.server.log(f"Adjusted flap lock mode to {lock_mode} based on conditions")
```

## Tips for Effective Automations

1. **Use Conditions Wisely**: Add time-based conditions to prevent actions at inappropriate times
2. **Test Gradually**: Start with notifications before implementing automatic locks
3. **Consider Pet Behavior**: Some cats are more independent; adjust schedules accordingly
4. **Backup Plans**: Always have a manual override method
5. **Monitor Battery**: Create alerts for low battery states on flaps
6. **Group Actions**: Use action groups to control multiple devices simultaneously

## Action Group Examples

### Quick Lockdown
```
Name: Quick Pet Lockdown
Actions:
  - Set all cat flaps to "Locked Out Only"
  - Set all pets to "Indoor Only"
  - Set hub LEDs to High (visibility)
```

### Morning Routine
```
Name: Morning Pet Routine
Actions:
  - Unlock all cat flaps
  - Allow all pets outside
  - Set hub LEDs to Medium
```

### Away Mode
```
Name: Away Mode - Pets
Actions:
  - Lock all cat flaps (Locked Out Only)
  - Set all pets to Indoor Only
  - Dim hub LEDs to Low
```

## Voice Control Integration

If using HomeKit Bridge or Alexa/Google Home integration:

**Example Voice Commands**:
- "Lock the cat door" → Triggers Lock action on flap
- "Let the cat out" → Triggers Unlock action on flap
- "Where is Fluffy?" → Reads pet location state

## Notification Templates

**Rich Notifications**:
```
Title: Pet Status Update
Body: [Pet Name] is now [Location]
Last seen: [Last Seen Time]
Indoor Only: [Yes/No]
```

**Critical Alerts**:
```
Title: ⚠️ Pet Alert
Body: [Pet Name] has been outside for [X] hours
Action Required: Check on pet
Flap Status: [Lock Mode]
```
