# Moving to a new OpenCore, and publishing it

Two things, in that order. Neither is automatic on purpose: a new OpenCore
changes what every machine boots with, and a release is what people download.

## 1. The OpenCore bump

Everything an EFI rests on comes out of one release — the boot files, the
drivers, the tools, the `Sample.plist` every config is layered onto, and the
`ocvalidate` that checks the result. Updating any of them separately is how a
config drifts from the OpenCore it will run under, so one tool does all of it:

```
python3 tools/opencore.py 1.0.9            # what would change
python3 tools/opencore.py 1.0.9 --write    # change it
```

The dry run prints every binary it would replace with the before and after
hash, and names what OpenCore's own release does not carry. `HfsPlus.efi` is
acidanthera's OcBinaryData and ships on its own schedule: `--write` fetches today's
and records its hash in `vendor/ocbinarydata.lock`. Read that line of the diff; it
goes into every EFI.

`--write` replaces the binaries, vendors the new `Sample.plist`, the two
Utilities and `macrecovery` under `vendor/opencore/<version>/`, removes the version
before it — one vendored version, so nobody has to know which sorts last — and
rehashes `profiles/catalogue.toml`.

`macrecovery` travels with its `boards.json`, which is where the Recovery tab's
list of macOS versions comes from. A new OpenCore usually brings a newer board
list, so that list moves with the bump rather than on its own; if a macOS
appears or disappears from the Recovery tab after an update, this is why.

Whether any hash moves depends on the new sample. Going from 1.0.5 to 1.0.7
moved none of the 179, because nothing the profiles layer onto had changed. If
some do move, that is the diff to read: it is every published config changing.

A new *required* key is the case the rehash cannot see. 1.0.8 added
`UEFI -> Drivers[] -> HideVerbose`: the profiles had no such key, so every hash
stayed put while every config failed the new `ocvalidate` with "Missing key
HideVerbose". The build step below is what catches it. The fix was the key at
its failsafe (`false`, so nothing behaves differently) in every driver entry,
and that did move all 179 hashes. It also means a config from here no longer
validates on 1.0.7, whose `ocvalidate` has no schema for the key -
`profiles/support.toml` records that, measured.

### Then check it

```
python3 tools/verify.py --comments     # 179/179 configs match their hash
python3 tools/selftest.py              # everything else
python3 tools/build.py --platform laptop --cpu kaby-lake --out /tmp/oc
```

The last one has to end in `ocvalidate  clean`. If it stops with nothing
printed, look at the executable bit before anything else — the release zip
ships the Linux builds of `ocvalidate` and `macserial` unexecutable, and a
build that shells out to one of those stops dead with no output at all.
`tools/opencore.py` sets the bit, `tools/fetch_oc.py` sets it in the cache, and
`selftest.py` refuses a tree where git has recorded any of them as `100644`.
All three exist because this happened.

### Record what it was tested against

`profiles/support.toml` is measured, not asserted. To add the new version to
the tested list:

```
OC_CACHE=.oc-cache python3 tools/matrix.py 1.0.8 1.0.9 --write
```

It validates every profile against each version named and rewrites the range.
Nothing here decides that a version works; the run does.

## 2. The release

### What the version number is

**The tag follows OpenCore, not this repository.** `v1.0.8` means the EFI it
builds is OpenCore 1.0.8. It is not a count of features, and it does not go up
because something here got better: the number tells somebody which OpenCore
they are about to boot, which is the only thing about it they cannot see from
the outside.

So there are two kinds of release:

| | |
|---|---|
| **A new OpenCore** | Section 1, then tag `v<that version>`. Everything that has landed here since rides along. |
| **Everything else** | Republish the tag that is already out. Same number, new assets. |

Republishing is what happens when work lands and OpenCore has not moved. Wait for
the commit's checks to be green, then move the tag:

```
git tag -f v1.0.8 && git push -f origin v1.0.8
```

The push runs `release.yml`, which tests again, rebuilds every package from the
commit the tag now points at, and replaces the assets and the notes. Do not run it
by hand as well: that builds the default branch. Every republish is an update offered
to everybody, so it is worth doing seldom and worth trying first - with the package,
on a machine that has nothing of this one's.

### Write what changed

`docs/releases/v<version>.md` is the release page: what is different in this
package since the last one - OpenCore, kexts, what the builder and the window
do now. Not how to use it; that is the guide's job, and the workflow appends a
short list of the files with a link to it. The workflow refuses to publish a
tag that has no notes file. A republish edits the same file.

### Tag it, and the workflow does the rest

```
git tag v1.0.9 && git push origin v1.0.9
```

`release.yml` then:

1. verifies the kext lock and all 179 configs before building anything,
2. builds `EFI-base.zip` and `configs.zip`,
3. builds the console `HackintoshEFIBuilder.exe`,
4. builds the window and its engine for Windows, Linux and macOS, and zips each
   as `HackintoshEFIBuilder-<system>.zip`,
5. publishes them all under the tag.

It can also be started by hand from the Actions tab with a tag as input, which
is the way to re-publish without moving a tag.

### What the packages are

Each `HackintoshEFIBuilder-<system>.zip` holds two programs:

| system | what is in the zip |
|---|---|
| macOS | `Hackintosh EFI Builder.app`, with the engine inside it |
| Windows | `HackintoshEFIBuilder.exe` and `EFIBuilderEngine\` beside it |
| Linux | the two programs; the AppImage is a file of its own beside the zip |

On macOS the engine lives at `Contents/Resources/EFIBuilderEngine`: a .app that
reads files next to itself stops working the moment somebody drags it to
Applications. The bundle is ad-hoc signed, because an unsigned binary does not
start at all on Apple silicon - it is still not *notarised*, so the first open is
refused until it is allowed in System Settings.

Both are needed. The window reimplements none of the engine: it asks it for
everything and draws the answers. CI proves the packaged pair is the one being
used — the render step fails unless the window reports `engine: beside this
window`, which it can only do when the engine is the one shipped beside it and
not a clone lying around.

Neither is signed. Windows SmartScreen will warn on first run and macOS will
refuse a downloaded copy until it is allowed in System Settings. Signing costs
money and is a decision nobody has taken yet.

## The other refresh, which is not this

`refresh.yml` runs weekly and regenerates the tables that describe other
people's work — the GPU guide, AppleALC's layouts, the framebuffer and card reader
tables, the Mac models, the licences and the community registry. The kexts' device
lists, Apple's Mac support metadata and OCLP's patch list are refreshed by hand. It opens a pull request and
never merges: a change there is a change to what people are told about their
hardware, and that is worth reading.

An OpenCore bump is not part of it, and should not be. A table going stale
misinforms; the wrong OpenCore does not boot.
