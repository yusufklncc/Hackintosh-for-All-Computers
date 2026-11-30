---
title: Building for another machine
---

# Building for another machine

Detection reads the computer it runs on. If you are preparing the USB on a
working PC for a different one, everything it finds - graphics, audio codec,
network cards, NVMe, trackpad - belongs to the wrong machine, and you do not
want any of it in the config.

## With a hardware report

The fix is to take the report on the target machine and carry it over.

1. On the machine you are building **for**, run the program and press
   **Save this machine's report** under the table on the **Machine** pane. It
   writes one small JSON file: CPU, board, graphics, PCI, USB and audio ids,
   NVMe models. On Windows and Linux it also saves the firmware's ACPI tables in an
   `ACPI` folder beside it, which is what the SSDTs are written against.

    The EFI pane's fourth answer, *Neither - just write this machine's report*,
    writes the JSON without the folder.

2. Copy both to the computer you are building **on**, side by side - by USB stick,
   mail, anything. The JSON holds no serial numbers. The tables are raw firmware:
   `MSDM` and `SLIC`, which carry the Windows licence, are left out.

3. There, press **Open a report** on the Machine pane and pick the file. The
   pane then shows that machine, and the EFI and USB stick panes work for it -
   the builder no longer asks which machine, and the stick's advice is about
   that machine's network. Answering *Another machine, and I have its hardware
   report* in the EFI pane still works too.

Every question and every piece of advice then applies to that machine.

## Without one

Answer *Another machine, and I do not have one*. Nothing is detected and nothing
is guessed at; instead you are asked which Ethernet, Wi-Fi and Bluetooth it has,
by name, from the drivers this repository ships.

!!! warning "What a name cannot tell it"
    Graphics, audio and the trackpad need the report. They cannot be worked out
    from a model name, and the builder will not pretend otherwise.
