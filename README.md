# macOS on All Computers

**English** · [Türkçe](README.tr.md)

<p align="center">
  <img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/All%20macOS.png" alt="macOS, Yosemite to Tahoe">
</p>

<p align="center">
  <b><a href="https://yusufklncc.github.io/Hackintosh-for-All-Computers/">Website</a></b> &nbsp;·&nbsp;
  <b><a href="https://yusufklncc.github.io/Hackintosh-for-All-Computers/app/">Guide</a></b> &nbsp;·&nbsp;
  <a href="https://yusufklncc.github.io/Hackintosh-for-All-Computers/tr/">Türkçe site</a> &nbsp;·&nbsp;
  <a href="../../releases/latest">Download</a>
</p>

**One program reads your machine, says what macOS makes of each part, writes the
OpenCore EFI folder it needs, and puts it on a USB stick with macOS.** It runs on
Windows, macOS and Linux, with nothing to install beside it.

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/machine.png" alt="The Machine pane"></picture>
</p>

> [!NOTE]
> Whether macOS runs is up to the hardware. The program says what it knows, and
> says `unknown` where no table here says anything - which is not that it fails.

## Get it

| | |
|---|---|
| **Windows** | [`HackintoshEFIBuilder-win-x64.zip`](../../releases/latest/download/HackintoshEFIBuilder-win-x64.zip) - unzip anywhere and run `HackintoshEFIBuilder.exe` |
| **macOS** | [Apple silicon](../../releases/latest/download/HackintoshEFIBuilder-osx-arm64.zip) or [Intel](../../releases/latest/download/HackintoshEFIBuilder-osx-x64.zip) - unzip, drag the `.app` to Applications, open it |
| **Linux** | [`HackintoshEFIBuilder-linux-x64.AppImage`](../../releases/latest/download/HackintoshEFIBuilder-linux-x64.AppImage) - `chmod +x` it and run it |

Each package carries two programs, the window and `EFIBuilderEngine`, the builder
it runs. Keep them together. No .NET, no Python, no runtime of any kind.

> [!IMPORTANT]
> Neither program is signed, so **the first run is refused on Windows and on
> macOS**. On Windows that means turning Smart App Control off; on macOS, trying
> to open it once and then allowing it in Privacy & Security. Both are written
> out step by step in [When your system blocks it](https://yusufklncc.github.io/Hackintosh-for-All-Computers/blocked/).

## What it does

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/built-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/built.png" alt="The EFI pane after a build" width="49%"></picture>
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/usb.png" alt="The USB stick pane" width="49%"></picture>
</p>

- **Machine** - each part, the kext that drives it, the macOS releases the
  machine can run and the part that sets each end. Saves a report with no serial
  numbers, so an EFI can be built for a computer that is somewhere else.
- **EFI** - one question at a time. What was detected is marked and you still
  choose; the two expert questions take the detected answer unless you ask for
  them, and any answer can be gone back to.
- **USB stick** - three ways to get macOS on it: Apple's recovery, the whole
  installer for a machine with no network, or an installer image made on a Mac.
- **Compatible Hardware** - 738 devices across 8 categories, and a Community tab
  for drivers nobody here wrote: in their own words, never added unless you say
  yes, and taken out again with one button.
- **Kexts** - the 42 kexts inside, and the 533 device ids they claim.
- **About** - where every answer came from, and the updates.

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/hardware.png" alt="The Compatible Hardware pane" width="49%"></picture>
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community-light.png"><img src="https://raw.githubusercontent.com/yusufklncc/Hackintosh-for-All-Computers/main/Resources/App/community.png" alt="The Community tab" width="49%"></picture>
</p>

The window reimplements none of the builder: it runs the program a terminal runs
and draws its answers. Everything here can be done [without it](https://yusufklncc.github.io/Hackintosh-for-All-Computers/terminal/).

## When it goes online

Building an EFI needs no network. It goes online once when it opens, to ask
GitHub whether a newer build is out - **About** has the switch - and otherwise
only for what you ask it to download: macOS and its recovery from Apple,
UnPlugged, an update, a community driver, or the Intel Wi-Fi build for a macOS
the one inside does not cover. [The whole list](https://yusufklncc.github.io/Hackintosh-for-All-Computers/app/#when-it-goes-online).

Nothing of Apple's is redistributed here: no installer, no BaseSystem, no image.

## The guide

In English and Turkish, the whole way:
[the app](https://yusufklncc.github.io/Hackintosh-for-All-Computers/app/) ·
[get your EFI](https://yusufklncc.github.io/Hackintosh-for-All-Computers/efi/) ·
[make the USB stick](https://yusufklncc.github.io/Hackintosh-for-All-Computers/usb/) ·
[a stick that needs no network](https://yusufklncc.github.io/Hackintosh-for-All-Computers/offline/) ·
[BIOS settings](https://yusufklncc.github.io/Hackintosh-for-All-Computers/bios/) ·
[installing](https://yusufklncc.github.io/Hackintosh-for-All-Computers/installation/) ·
[after installing](https://yusufklncc.github.io/Hackintosh-for-All-Computers/post-installation/) ·
[check compatibility](https://yusufklncc.github.io/Hackintosh-for-All-Computers/compatibility/)

## Working on this repository

The 179 configs are generated from a small set of profiles rather than stored.
The builder, the hardware tables and the gate that proves a profile change did
not alter what anyone downloads are documented in [tools/README.md](tools/README.md).
The site is [guide/](guide/), one file per page per language:

```
pip install -r guide/requirements.txt
mkdocs serve
python3 tools/shots.py      # takes the pictures of the window again
```

If you hit a problem, open an issue with what you have and what happened.
**Save this machine's report** on the Machine pane writes a `machine.json` with
no serial numbers in it - attaching that turns a guess into an answer.

<br>

<h1> Donate - Bağış </h1>
<p align="center">
<a href="https://raw.githubusercontent.com/yusufklncc/yusufklncc/main/Donate%20-%20Ba%C4%9F%C4%B1%C5%9F.md">
  <img src="https://raw.githubusercontent.com/yusufklncc/yusufklncc/main/Resources/Donate.png" width="300"></a>
</p>
