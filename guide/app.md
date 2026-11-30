---
title: The app
---

# The app

Everything is in one download. Take the package for your system from
[Releases](https://github.com/yusufklncc/Hackintosh-for-All-Computers/releases),
unzip it, and run it.

=== "Windows"

    `HackintoshEFIBuilder-win-x64.zip`

    Unzip it anywhere and run `HackintoshEFIBuilder.exe`.

=== "macOS"

    `HackintoshEFIBuilder-osx-arm64.zip` for Apple silicon,
    `HackintoshEFIBuilder-osx-x64.zip` for Intel.

    Unzip it, drag `Hackintosh EFI Builder.app` into your Applications folder,
    and open it from there.

=== "Linux"

    `HackintoshEFIBuilder-linux-x64.AppImage`

    ```
    chmod +x HackintoshEFIBuilder-linux-x64.AppImage
    ./HackintoshEFIBuilder-linux-x64.AppImage
    ```

    Or `HackintoshEFIBuilder-linux-x64.zip`, unzipped and run.

No .NET, no Python, no runtime of any kind. Each package carries two programs -
`HackintoshEFIBuilder`, the window, and `EFIBuilderEngine`, the builder it
runs. Keep them together.

The window reimplements none of the builder. It runs the same program a
terminal runs and draws its answers, so a screen here cannot say something the
console would not.

!!! warning "The first run is refused, on Windows and on macOS"
    Neither program is signed by a company that pays Microsoft or Apple. That
    is one dialog on each system, and [When your system blocks
    it](blocked.md) has the steps.

## The six panes

In the order the work goes - the machine, the EFI for it, the stick it boots
from - and then three that are there to look things up.

### Machine

Where it opens: the model name, what each part is, whether macOS drives it,
which kext does the driving, and the oldest macOS this hardware can boot
together with the part that sets that floor.

`unknown` means no table here claims the device - not that it fails.

Under the table, **Save this machine's report** reads this machine into a single
JSON file and, on Windows and Linux, saves its ACPI tables in an `ACPI` folder
beside it - carry both to the computer you build on. The JSON holds no serial
numbers and is safe to send to someone who is helping you. The tables are the
firmware's own, as they are: the two that carry a Windows licence, `MSDM` and
`SLIC`, are left out, and the rest can still name the maker and the board. **Open a
report** does the other half: the pane then shows that machine, and the EFI
builder - with the tables, when they are beside the report - and the USB stick
advice are about it too.

[Building for another machine :material-arrow-right:](another-machine.md){ .md-button }

![The Machine pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine.png#only-dark)
![The Machine pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine-light.png#only-light)

### EFI

Asks the questions, one at a time, and writes the EFI folder. Where the machine
can tell it something the option is marked *detected* and you still choose; which
framebuffer takes the detected answer unless **Advanced** is ticked. Any
answer can be gone back to, and it ends with what was written and what is left
to do by hand.

[Get your EFI :material-arrow-right:](efi.md){ .md-button }

![The EFI pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/builder.png#only-dark)
![The EFI pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/builder-light.png#only-light)

### USB stick

Puts macOS and the EFI on a stick, in three steps: how macOS gets onto it, which
macOS, which stick. The first step offers three ways, and marks the one that
fits the machine being installed:

- **Recovery** - about 700 MB that boots and downloads the rest of macOS during
  the install, so that machine needs a network card macOS drives. It is
  downloaded straight onto the stick, beside the EFI.
- **No network** - Apple's whole installer and UnPlugged, for a machine with no
  network macOS can use. See [A stick that needs no network](offline.md).
- **Installer image** - from an Install macOS app, with legacy BIOS boot, as an
  image balenaEtcher writes to any stick. macOS only, because Apple's
  `createinstallmedia` is a Mac program; it asks for an
  administrator password, and shows the script first. See
  [Building the stick on a Mac](mac-installer.md).

Which way is marked comes from the machine's network: recovery pulls macOS down
*on that machine*, so a laptop whose only card is a Realtek Wi-Fi boots the
installer and then stops. If its Ethernet is driven it says to use a cable.

It lists removable disks only, never the one the computer booted from; when it
cannot tell which that is, it lists none. On a Mac it erases in the layout the
chosen way needs, once the disk's identifier has been typed, and only if the disk
is still the one that was listed. On Windows and Linux it erases nothing: it gives
the commands.

![The USB stick pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb.png#only-dark)
![The USB stick pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb-light.png#only-light)

### Compatible Hardware

Lists 738 devices across 8 categories - what this EFI has an answer for -
searchable by name, id or kext, and filterable by category, vendor and support.
It is read out of the same tables a build reads, so it cannot drift from what
the builder would do.

Its **Community** tab is the other half: drivers and add-ons nobody here wrote,
one card each - what the project covers and says about itself, its release and
licence, who uploaded the file, what it needs and what it cannot sit beside.
*AI-written* and *AI-assisted* are shown with what they rest on, and **Report
how it ran** opens an issue with your processor and matching device ids filled
in, for you to read before sending. Recommended means somebody named has run it;
the rest are experimental by their own account, or only watched. See
[Drivers somebody else is writing](compatibility.md#drivers-somebody-else-is-writing).

![The Community tab](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community.png#only-dark)
![The Community tab](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community-light.png#only-light)

![The Compatible Hardware pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware.png#only-dark)
![The Compatible Hardware pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware-light.png#only-light)

### Kexts

Lists the 42 kexts that ship inside the program, with the project each comes
from, its version, its licence, and how many device ids it claims - read out of
the kexts themselves rather than from a list somebody kept. They are filed by
what they are for, and one that matches no device says what it does in its own
project's words, where the project has any.

![The Kexts pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/kexts.png#only-dark)
![The Kexts pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/kexts-light.png#only-light)

### About

Names where every answer comes from: which tool fetched each table, whether it
was derived, measured, quoted or reported - and the areas with no source at all,
said plainly instead of guessed.

It is also where the program keeps itself current. When it opens it asks the
release once whether a newer build is out - a release keeps its number while
its packages are rebuilt, so it compares the commit each was built from - and
if one is, an **Update available** button appears in the sidebar. **Install
it** downloads the package for your system, refuses it unless its SHA-256 is the
one the release lists, closes the program, swaps in the new one and opens it
again; if the swap fails the old one is put back, and says why. Only the program is replaced: an EFI, a report or a recovery you made
beside it stays. Because the program downloads it itself, Windows and macOS do
not ask to allow it again. The check at start can be switched off there, and
**Check now** asks on demand.

On a Mac the program keeps what it makes in `Documents/Hackintosh EFI Builder`
rather than inside the app, which an update replaces whole.

![The About pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/about.png#only-dark)
![The About pane](https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/about-light.png#only-light)

## When it goes online

Building an EFI needs no network. These are all the times the program opens a
connection:

| When | To | For |
|---|---|---|
| It opens | GitHub | Whether a newer build is out. **About** switches it off |
| You press **Install it** | GitHub | The update, refused unless its SHA-256 is the one listed |
| You fetch a recovery, or ask which macOS is current | Apple | About 700 MB; the list |
| You pick **No network** on the USB stick pane | Apple, GitHub | The list of installers, the one you choose, the recovery that boots it, and UnPlugged |
| You say yes to a community driver | GitHub | Its release and what its steps fetch, each at a recorded SHA-256 |
| You add Intel Wi-Fi for a macOS the build inside does not cover | GitHub | That AirportItlwm build, refused unless its SHA-256 is the one recorded |

None of these sends anything about your machine. Opening a project goes through
your browser, and so does **Report how it ran**: that form's address carries your
processor and the matching device ids to GitHub as it opens, for you to read
before you send it.
