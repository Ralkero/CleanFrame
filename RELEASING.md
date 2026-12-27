# Releasing

A version tag makes GitHub test, build and test again, and then prepare a release as a **draft**. Nothing is public until you
press *Publish*. Pushing to a branch only tests and builds.

## Numbers

[Semantic versioning](https://semver.org): `0.3.0-beta.1`, `0.3.0-beta.2`, `0.3.0`. A version with a hyphen is a
prerelease; the app offers those only to people who use one already or ask for them. The number is in one place,
`src/cleanframe/__init__.py`. The app, its file properties, the installer, file names, release notes and update check take it
from there, and the workflow refuses a tag that differs.

## Steps

1. Set the version, and write its part of `CHANGELOG.md` under a heading that starts with the same number.
2. Merge into `main` and wait until the workflow **Windows** is green.
3. **Test on a real AMD card**, because GitHub's computers have none. See below.
4. Tag that commit and push the tag:

   ```powershell
   git tag -a v0.3.0-beta.1 -m "CleanFrame 0.3.0-beta.1"
   ```

   ```powershell
   git push origin v0.3.0-beta.1
   ```

5. After about 20 minutes, open the draft on the [releases page](https://github.com/Ralkero/CleanFrame/releases). Download
   the installer from it, install it, and clean one video.
6. Read the notes and publish. For a beta, leave *Set as a pre-release* ticked.

If something is wrong, delete the draft and the tag, fix it and start again. A **published** version is never replaced: the
workflow refuses. Raise the number instead.

## Test on a real card

GitHub shows that the app installs, starts, downloads AI for the processor and works on a bare Windows. It says **nothing**
about graphics cards. Before a release, on a computer with an RX 9070 or 9070 XT:

```powershell
scripts/build_all.ps1 -Clean -Install -Engine D:\cf-test
```

`D:\cf-test` is a data folder with the AMD engine and all three models. Make it with the app that was just built:

```powershell
$env:CLEANFRAME_HOME = 'D:\cf-test'; dist\CleanFrame\CleanFrame.exe
```

Then by hand: complete the setup, open a real video, paint, preview with High quality, export, close, open the project
again and preview: nothing may be rendered again. Listen to the sound, best with a person speaking in the picture. Close with a job in the queue, open
again, press "Go on". `packaging/acceptance.py` ([BUILDING.md](BUILDING.md)) does most of this by itself, but it cannot hear or see like a person. Write the date, card and driver into `PROJECT_STATE.md`.

If `runtimes.json` changed, also install the engine from nothing, and update from the previous release.

## Running the workflow by hand

*Actions → Windows → Run workflow* tests and builds any branch. The files are kept for 14 days under *Artifacts*.

## Signing

The files are not signed. Windows therefore warns people, and some virus scanners are suspicious of new programs. Options,
as of December 2026:

| | Cost | |
|---|---|---|
| [SignPath Foundation](https://signpath.org) | Free for open source | Needs an application, and builds on GitHub, which this project has. **Look at this first** |
| Azure Artifact Signing | Monthly fee | Only for certain countries and verified identities |
| Certificate from an authority | Yearly fee | The key must be on hardware or in a cloud service |

A signature does not end the SmartScreen warning at once. That also depends on how many people have used a file.

The build is ready for it. Set `CLEANFRAME_SIGN` to a command in which `$f` stands for the file, and the programs, the
installer and the uninstaller are signed:

```powershell
$env:CLEANFRAME_SIGN = 'signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /a $f'
```

Never put a certificate or password into the repository.
