# Sure Petcare Plugin for Indigo Domotics

Control your Sure Petcare devices (cat flaps, hubs, pets, feeders and Felaqua water bowls) through Indigo Domotics!

## 📚 Documentation

- **[Quick Start Guide](Docs/INSTALL.md)** - Get up and running in 5 minutes
- **[Full Documentation](Docs/README.md)** - Complete feature list and configuration guide
- **[Example Automations](Docs/EXAMPLES.md)** - Ready-to-use automation scripts and ideas
- **[Changelog](Docs/CHANGELOG.md)** - Version history and updates

## 🚀 Quick Installation

1. **Install plugin**: Double-click `SurePetcare.indigoPlugin`
   - Dependencies (SurePy, aiohttp, etc.) install automatically from `requirements.txt`
   - No manual pip installation needed
   - The first start needs internet access and may take 1-2 minutes

2. **Create devices**:
   - Account Device (with your Sure Petcare login)
   - Hub Device (optional)
   - Cat Flap Device (Microchip Cat Flap Connect)
   - Pet Devices (one per pet)
   - Pet Feeder / Felaqua Devices (optional)

3. **Start automating!**

## ✨ Features

### Hub
- Monitor online status
- Control LED brightness (Off / Dim / Bright)

### Cat Flap
- Lock/unlock with 4 modes (curfew mode is shown too)
- Battery, online and signal monitoring
- Integrates as Indigo lock device

### Pets
- Track location (inside/outside)
- Set indoor-only restrictions
- Manual location control
- A linked Location relay device per pet (on = home, off = away), created automatically, with `StatusText` ("In at 09:15", "Out yesterday at 22:10")
- Integrates as Indigo lock device

### Pet Feeder and Felaqua
- Feeder: weight of each bowl, last change, total food
- Felaqua: water remaining and last change

## 🔒 Lock Modes Explained

**Cat Flap Lock States:**
- 🔓 **Unlocked** = Cats can enter and exit freely
- 🔒 **Locked** = Prevents going outside (locked out only mode)

**Pet Lock States:**
- 🔓 **Unlocked** = Pet can go outside
- 🔒 **Locked** = Pet restricted to indoors only

## 📋 Requirements

- **Indigo Domotics 2024.2.0 or later** (includes API 3.4 for automatic dependency management)
- Python 3 (included with Indigo; 3.13 on Indigo 2025.2)
- Sure Petcare account with registered devices

**Note**: Dependencies (SurePy library, aiohttp, etc.) install automatically - no manual setup needed!

## 🎯 Use Cases

- **Nighttime curfew**: Lock cats inside at night
- **Security integration**: Control access when away from home
- **Weather-based**: Lock during bad weather
- **Pet tracking**: Know where your pets are
- **Multi-pet management**: Different rules for different pets

## 📝 Version

Current version: **2.0.10** (Requires Indigo 2024.2.0+)

## 📦 About the SurePy version

SurePy 0.10.0 and later need Python 3.14.2+, while Indigo 2025.2 runs Python 3.13.
`requirements.txt` therefore uses a pinned SurePy commit on Python below 3.14 and
switches to the PyPI release on 3.14+ by itself. See [CHANGELOG](Docs/CHANGELOG.md).

## 🔗 Links

- GitHub: https://github.com/durosity/Indigo-Sure-Petcare
- SurePy Library: https://github.com/benleb/surepy
- Sure Petcare: https://www.surepetcare.com

## 📄 License

This plugin is provided as-is. Ensure compliance with Sure Petcare's terms of service.

---

**Need help?** Check the [full documentation](Docs/README.md) or [troubleshooting guide](Docs/README.md#troubleshooting).
