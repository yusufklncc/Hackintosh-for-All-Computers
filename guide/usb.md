---
title: Make the USB stick
---

# Make the USB stick

The stick needs two things: the `EFI` folder you just built, and macOS itself.
The **USB stick** pane offers three ways to get the second, all from Apple.

| | Where macOS comes from | What it costs |
|---|---|---|
| **Recovery** | The program downloads it from Apple | About 700 MB. Boots, connects, and downloads the rest of macOS on the machine being converted. Needs a network card macOS already drives. Any 2 GB stick. |
| **No network** | The program downloads Apple's whole installer | 6 to 19 GB, High Sierra and later. Installs with no network at all. 32 GB stick for Sequoia and Tahoe, 16 GB for the rest. See [A stick that needs no network](offline.md). |
| **Installer image** | An *Install macOS* app you already have | On a Mac only. See [Building the stick on a Mac](mac-installer.md). |

Recovery is the shorter road. **No network** is the answer when the machine has
no network macOS can use during the install, or when the connection is too slow
to trust.

## With recovery - the program does all of it

1. Open the **USB stick** pane. Its first step offers three ways; choose
   **Recovery**. It is marked *for this machine* when the machine being
   installed has a network card macOS drives.

2. Pick the macOS. Each tile is a release the board table OpenCore ships can
   ask Apple for, newest first.

3. Pick the stick. It lists the removable disks it can see and says, for each,
   whether it is ready as it stands - FAT32 under GPT with room - or has to be
   erased first. On a Mac, erase it there: it asks for the disk's identifier. On
   Windows and Linux the pane gives the commands to run as an administrator.

4. Press **Put it on the stick**. The recovery downloads straight onto the stick
   and the EFI is copied beside it:

```
/Volumes/USB/
├── EFI/                       the folder the builder wrote
└── com.apple.recovery.boot/   BaseSystem.dmg + BaseSystem.chunklist
```

That is the whole stick. Nothing goes inside `EFI` that was not already there,
and the recovery folder is not inside it either - OpenCore looks for that name
beside itself.

Boot from the USB and pick the recovery entry in OpenCore's picker. It is named
after the stick, with *(dmg)* behind it - `USB (dmg)` - or *macOS Base System*. Pick
it, and the installer downloads the rest of macOS itself.

!!! warning "The download happens on the machine being converted"
    Not on the one that made the stick. That machine needs Ethernet, or a Wi-Fi
    card macOS already drives, while it installs.

    **The USB stick pane says which of these you are**, on its second step,
    reading it off the machine the Machine pane shows - this one, or the report
    you opened there:

    | What it says | What it means |
    |---|---|
    | *This machine can download during the install* | Wi-Fi has a macOS driver. Nothing else to do. |
    | *Use an Ethernet cable for the install* | Your Wi-Fi has no macOS driver, but your Ethernet does. Recovery works — plug a cable in before you start. This is the common case on laptops with Realtek Wi-Fi. |
    | *Recovery cannot finish on this machine* | No driver here takes either card, or none was found. The pane marks **No network** instead - see [A stick that needs no network](offline.md) - or fit a supported card. |
    | *Not known for this machine* | No report to read, or no device in it. It will not guess. |

Now you can boot from USB.

!!! danger "Before you sign in to anything Apple"
    The program gives each build a serial number, MLB and UUID of its own, but
    `ROM` is a placeholder (`11:22:33:44:55:66`) because it has to be your own
    machine's MAC address. A config taken ready-made from a download shares all
    four with everyone who took it.

    Generate your own with the [Post installation](post-installation.md) steps
    before signing in to iCloud, iMessage or FaceTime.

!!! tip "If you have a Mac, and the target is a legacy BIOS machine"
    **Installer image** builds a full offline installer, the EFI and legacy
    boot onto one stick, inside a disk image you can clone again later. See
    [Building the stick on a Mac](mac-installer.md).

[Adjust BIOS settings :material-arrow-right:](bios.md){ .md-button .md-button--primary }
