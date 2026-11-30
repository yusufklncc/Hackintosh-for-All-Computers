---
title: What this is
template: home.html
hide:
  - navigation
  - toc
home:
  prefix: ""
  pill: "The newest release"
  title: "macOS on the PC<br><em>you already have.</em>"
  lede: "One program reads your machine, says what macOS makes of each part, writes the OpenCore EFI folder it needs, and puts it on a USB stick with macOS."
  get: "Download"
  get_for: "Download for {os}"
  read: "Read the guide"
  meta: "Windows, macOS, Linux · Yosemite to Tahoe · MIT"
  note: "Whether macOS runs is up to the hardware. The program says what it knows, and says unknown where it does not."
  alt_machine: "The Machine pane: each part of a laptop, whether macOS drives it, and which part sets the oldest and newest macOS"
  stat_devices: "devices in its tables"
  stat_kexts: "kexts inside it"
  stat_configs: "checked OpenCore configs"
  stat_community: "community projects followed"
  steps_title: "Three steps, <em>in order.</em>"
  steps_lede: "Each pane hands on to the next, and the sidebar ticks what is done."
  steps:
    - title: "Read the machine"
      text: "Every part, the kext that drives it, the macOS releases it can run and the part that sets each end. Preparing for another computer? Save a report there and open it here; it holds no serial numbers."
      link: "another-machine/"
      more: "Building for another machine"
      shot: machine
      near: true
      alt: "The Machine pane"
    - title: "Build its EFI"
      text: "One question at a time. What was detected is marked and you still choose; click any answer to go back to it. It ends with what was written, read back from the folder, and what is left to do by hand."
      link: "efi/"
      more: "Every question, and why"
      shot: built
      alt: "The EFI pane after a build: identity, kexts, audio layout, and what is left to do"
    - title: "Make the stick"
      text: "How macOS gets on, which macOS, which stick. A release past what the machine runs is marked with the part that stops it, and you can still pick it."
      link: "usb/"
      more: "Make the USB stick"
      shot: usb
      alt: "The USB stick pane: macOS releases, the ones past this machine marked"
  does_title: "Built for the machine <em>about to be replaced.</em>"
  does:
    - title: "Needs no network to build"
      text: "The tables, the kexts and OpenCore travel inside it. No .NET, no Python, nothing to install beside it."
    - title: "Installs with none, too"
      text: "Apple's whole installer on the stick, checked piece by piece, for a machine macOS has no network driver for. In recovery it is one line to type."
      link: "offline/"
      more: "A stick that needs no network"
    - title: "Takes Apple's files from Apple"
      text: "Recovery and installers are downloaded from Apple, on your computer, when you ask. Nothing of Apple's is redistributed here."
    - title: "Checks what it writes"
      text: "Every EFI it builds is checked with OpenCore's own ocvalidate, and every published config is held to a recorded hash, so a change cannot alter what others download without being seen."
    - title: "Keeps itself current"
      text: "It asks once at start whether a newer build is out - About switches that off - and, when you press Install, installs it only if its SHA-256 is the one listed."
    - title: "Works from a terminal"
      text: "The window runs the same program a terminal does and draws its answers. Everything here can be done without it."
      link: "terminal/"
      more: "Without the window"
  says_title: "It says what it knows, <em>and what it does not.</em>"
  says_lede: "The words on the Machine pane, and what each one means."
  says:
    - badge: "supported"
      tone: ok
      text: "A table here names this device and macOS has, or is given, a driver for it. Not a promise about every machine it sits in."
    - badge: "third-party driver"
      tone: warn
      text: "Apple has none; a community project claims it. Its stage and whether anybody ran it on this card are beside it."
    - badge: "not supported"
      tone: bad
      text: "A source says macOS does not drive it. For a card in a slot, replacing it is usually the answer."
    - badge: "unknown"
      tone: none
      text: "Nothing here says anything about it. Not that it fails."
  sources: "Where the answers come from, area by area: {derived} derived, {measured} measured, {quoted} quoted, {reported} reported by somebody who ran it, and {none} with no source, said plainly. The About pane lists them."
  community_title: "Drivers somebody else <em>is writing.</em>"
  community_text: "{n} community projects - Realtek Wi-Fi, Intel Xe and Arc, new NVIDIA and AMD cards, 2.5G Ethernet - described in their own words, with the release, the licence, who uploaded the file, and whether AI wrote it where that can be shown. None goes into an EFI unless you say yes, and any that does can be taken out again."
  community_link: "compatibility/#drivers-somebody-else-is-writing"
  community_more: "How they are chosen"
  alt_community: "The Community tab: one card per project, with its stage and its own words"
  download_title: "Download"
  download_lede: "One package, two programs inside: keep them together."
  downloads:
    - title: "Windows"
      text: "Unzip anywhere and run HackintoshEFIBuilder.exe."
      file: HackintoshEFIBuilder-win-x64.zip
    - title: "macOS, Apple silicon"
      text: "Unzip, drag the app to Applications, open it."
      file: HackintoshEFIBuilder-osx-arm64.zip
    - title: "macOS, Intel"
      text: "Unzip, drag the app to Applications, open it."
      file: HackintoshEFIBuilder-osx-x64.zip
    - title: "Linux"
      text: "chmod +x it and run it."
      file: HackintoshEFIBuilder-linux-x64.AppImage
  blocked: "The programs are not signed, so Windows and macOS refuse the first run."
  blocked_more: "One setting allows it"
  online: "What it connects to, and when:"
  online_link: "app/#when-it-goes-online"
  online_more: "the whole list"
---

## The short version

1. [Download the program](app.md) and run it. If your system refuses to open it,
   [that is expected and takes one setting](blocked.md).
2. [Answer the builder's questions](efi.md). It writes an `EFI` folder.
3. [Make the USB stick](usb.md) - the program fetches Apple's recovery and copies
   both onto it; on a Mac it formats it too.
4. [Set the BIOS up](bios.md), boot the stick, and
   [install macOS](installation.md).
5. [Set your own ROM and serial](post-installation.md) before signing in to
   anything Apple.

Everything above can also be done from a terminal, or by hand from two zip
files. That is all on one page: [Without the window](terminal.md). The terminal
produces exactly the same EFI folder.

## What it will not do

It does not guess. Where the machine can tell it something, the option is
marked *detected* and you still choose - detection can be wrong. One question
only an expert would change, the framebuffer id, takes the detected answer by
itself; it stays on screen marked as that, one click from being changed, and
**Advanced** asks it like the rest.

It does not claim to know hardware it has no data for. `unknown` next to a
device means no table here says anything about that device, not that it fails.

It does not redistribute Apple's software. No installer, no BaseSystem, no
image: the recovery download comes from Apple, over Apple's own protocol, using
the tool OpenCore ships for it. The macOS release icons in the USB stick pane are
Apple's, and are there to identify which release a tile stands for.

!!! question "Something went wrong"
    Open an issue with what you have and what happened. **Save this machine's
    report** on the Machine pane writes a `machine.json` with no serial numbers
    in it - attaching that
    turns a guess into an answer.
