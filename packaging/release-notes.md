**CleanFrame @VERSION@ for Windows 10 and 11, 64-bit.** Paint over something in a video, and it is rebuilt without it.
Everything runs on your computer.

> This is a test version. Keep your original videos. CleanFrame never changes them.

## Which file?

| File | For |
|---|---|
| **@INSTALLER@** (@INSTALLER_MB@ MB) | Most people. Installs without administrator rights. |
| @PORTABLE@ (@PORTABLE_MB@ MB) | Unpack it anywhere and start CleanFrame.exe. Data stays in that folder. |
| @SOURCES@ | Source code of the video and window libraries, for their licences. You do not need it. |

At the first start, CleanFrame looks at your hardware and offers the AI parts that fit. For an AMD RX 9070 or 9070 XT that
is a download of about 1.7 GB, for the processor about 0.2 GB. The "Fast" setting works without them.

**Windows will warn you**, because these files are not signed with a paid certificate: *Windows protected your PC*. Choose
*More info*, then *Run anyway*, if you downloaded the file from this page. To make sure it is the right file, compare
`Get-FileHash <file>` with SHA256SUMS.txt.

## What is new

@CHANGES@

## Good to know

- AI on the graphics card has been tested on one card, the AMD RX 9070 XT. Other cards use the processor for AI, which is
  much slower.
- ProPainter, the best quality setting, may only be used for non-commercial purposes. The app asks before installing it.
- [Known problems](https://github.com/Ralkero/CleanFrame/blob/@TAG@/KNOWN_ISSUES.md) ·
  [Installation](https://github.com/Ralkero/CleanFrame/blob/@TAG@/INSTALLATION.md) ·
  [Troubleshooting](https://github.com/Ralkero/CleanFrame/blob/@TAG@/TROUBLESHOOTING.md)
