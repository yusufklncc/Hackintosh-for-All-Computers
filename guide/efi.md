---
title: Get your EFI
---

# Get your EFI

Open the **EFI** pane and press start. It asks a handful of questions and
writes the folder.

Where it can read the answer off your machine it marks it *detected*, and you
still press Continue on it - detection can be wrong. One question only an
expert would change, **Which framebuffer id?**, is the exception in the window: it
takes the detected answer unless **Advanced** is ticked. The terminal asks every one.

Every answer stays above the question as a numbered chip, that one marked
*detected*. Click one, or **Back**, to return to that question: the answers
before it are given again for you. What the engine prints on the way is under
**Show details**.

When it ends, the pane shows what was written, read back from the folder - the
Mac it presents as, the kexts, the audio layout, SecureBootModel - and what
`NEXT-STEPS.txt` leaves to do by hand. A community driver you said yes to is
listed there with **Take out**; see [Taking one out
again](compatibility.md#taking-one-out-again).

## What your hardware means for macOS

First it says what it found:

```
Hardware for macOS  from this machine

  CPU          Intel(R) Core(TM) i5-4200U CPU @ 1.60GHz  supported     haswell, laptop profile
  Graphics     Intel(R) HD Graphics Family  [8086:0a16]  supported     Intel iGPU, haswell
  Audio        Realtek ALC283                            supported     AppleALC, 11 layouts to try
  Ethernet     Intel Ethernet                            supported     IntelMausi.kext  [8086:1559]
  Wi-Fi        Intel Wi-Fi                               supported     AirportItlwm.kext  [8086:08b3]
  Bluetooth    Intel Bluetooth                           supported     IntelBluetoothFirmware.kext
  Storage      no NVMe                                   -             nothing to add
  Trackpad     Alps Pointing-device                      supported     on PS/2
  Camera       TOSHIBA Web Camera - FHD                  supported     USB, so the class driver handles it

  Nothing here is known to be unsupported.
```

`unknown` means no table here has anything to say about that part, not that it
will fail. Nothing on this screen stops the build - if a card is unsupported it
says so and suggests replacing it, and the choice stays yours.

The **Machine** pane shows the same reading at any time, without starting a
build.

## The questions

```
[1] Which machine is this EFI for?
      detected: This machine
       1) This machine <- detected
       2) Another machine, and I have its hardware report
       3) Another machine, and I do not have one
       4) Neither - just write this machine's report, to build for it elsewhere
      > 1

[2] Use what was detected, or answer for yourself?
       1) Use it
       2) Answer for myself
      > 2

[3] What kind of machine is this?
      detected: Laptop
       1) Desktop
       2) Laptop <- detected
      > 2

[4/6] Which CPU generation?
      detected: Kaby Lake
      ...
      10) Kaby Lake <- detected
      > 10

[5/6] Board or laptop brand?
      detected: HP
       3) HP <- detected
      > 3

[6/6] Which macOS are you installing?
      ...
```

Answering **Use it** skips the next three. The **first** question matters because the USB stick is usually made on a
computer that already works, not on the one being built for. See [Building for
another machine](another-machine.md).

### Which macOS, and why it is not only about kexts

A config claims a Mac identity, and macOS decides what it will install from that
identity rather than from your hardware.

!!! example "The failure this prevents"
    Ask for Tahoe on a config that claims `MacBookPro14,1` and the install stops
    without saying why, because Apple serves that model up to Ventura.

The builder checks this before you get there. If the identity in your profile is
not served the release you asked for, it names the ones that are and offers to
set one - same family first, and never the identity already in use. Decline and
it builds what you asked for and tells you what will happen.

## What it offers along the way

None of these are asked unless your answers make them relevant, and every one of
them can be declined.

<div class="grid cards" markdown>

-   **SSDTs**

    SSDTTime works out from the machine's own ACPI tables what it can without
    asking, says what came of each, and then asks whether to open its menus for
    the rest. A laptop's embedded controller is left as it is.

-   **USB ports**

    On Windows, and only when the EFI is for that machine: mapping them there and
    then produces the port map macOS needs instead of the generic one. Anywhere
    else, a map you made is given with `--usb-map`.

-   **Framebuffer and device-id**

    On Intel graphics it offers the framebuffer id for your chip. Where the chip
    is one WhateverGreen does not list as it is, it asks whether to fake the
    device-id, quoting the sentence - or, where there is none, naming who reported
    what worked.

-   **Trackpad**

    An SMBus trackpad is asked about on its own, because PS/2 and SMBus want
    different kexts. I²C goes with the network cards' question, below.

</div>

## Network cards, and what goes with them

The network cards the machine has, an NVMe drive's kext and an I²C trackpad's, in
one question:

```
  Ethernet
      8086:15b8  needs IntelMausi.kext        Intel Ethernet, v1.0.8
  Wi-Fi
      8086:2723  needs AirportItlwm.kext      Intel Wi-Fi, v2.3.0

Add these to the EFI?
   1) Yes, for every macOS version they support
   2) Yes, for one macOS version only
   3) No, leave them out
```

Choosing **every version** puts each kext in with the macOS range it applies to
and lets OpenCore load the right one, so one EFI boots any of them. Choosing
**one version** puts in only what that release needs.

Intel Wi-Fi is the exception: it is built separately for each macOS, so it goes in
for the one you named. **No** leaves out everything the question covered, the NVMe
and trackpad kexts too.

---

Then it writes the `EFI` folder. An EFI that was there is kept beside it as
`EFI-previous`; a folder with anything else in it - another system's boot files, your
own - is refused and left alone. Community drivers the machine matches are asked
about last, one by one, and the window offers to open the folder.

[Make the USB stick :material-arrow-right:](usb.md){ .md-button .md-button--primary }
