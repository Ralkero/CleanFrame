# Test report: CleanFrame 0.3.0-beta.1 for Windows

24 and 25 December 2026. "The app" means the finished files, started without Python, Git or anything else from the
development environment on the search path, with a profile folder of its own.

**Where**

- **Here:** the development computer. Windows 11, Ryzen 9 5950X, RX 9070 XT 16 GB, driver 26.11.2, 32 GB RAM. Not a clean
  computer. The windows ran on a hidden desktop and were operated by a program, not by a person.
- **GitHub:** a fresh Windows Server 2025 for every run, without an AMD card, with a 1024×768 screen.
- **Bare Windows:** a Windows Server 2025 container on GitHub, without Python, Git or Visual C++ libraries.

"Automatic" tests are in the repository and run again for every change: `tests/` for the source, `packaging/test_app.py`
for the app. "By script" was done once for this version.

| Test | Result | Where and how | Not covered |
|---|---|---|---|
| 1. Clean start | Passed | Automatic, here, GitHub, bare Windows | |
| 2. Interface | Passed, with gaps | Automatic: opens, menus, dialogs, setup, About, fonts and styles compared by eye in pictures. Scaling from 125 to 300% by script | A person using it on a real screen. Dropping a file is tested in the source, not with a real mouse on the app |
| 3. Worker | Passed | Automatic: one worker, no console window, replaced after a crash, ends with the window | |
| 4. Opening videos | Passed | Automatic: many formats in the source, H.264 in the app | Other formats through the app itself |
| 5. Basic use | Passed | Automatic: paint, undo, redo, preview, check the picture, export in H.264, H.265 and AV1, sound copied exactly, no frame lost when the sound track comes first. In real use: a 1080p film of 4:18 with ProPainter, two places, rendered and exported in 47 minutes. Its export lost the last 16 frames, see below | |
| 6. AMD card | Passed | Here: LaMa, STTN, ProPainter run on the RX 9070 XT, 2.6 GB of its memory in use after the self-test, no fallback. Same speed as from source, see BENCHMARKS.md | Any other card |
| 7. Finished results stay | Passed | By script in the app: a project from the source version opened, a third area added, only its files were new, all others identical; nothing rendered again after a restart | |
| 8. 4K | Passed, with a gap | By script: 504 frames of 3840×2160, three areas, ProPainter, export in H.264 and H.265. The first 4 s compared: identical to the source version | The clip was generated and has no sound. No real 4K footage in the app |
| 9. Installing | Passed | Automatic: folder with spaces and foreign letters, start menu, project files, removal with and without data. Desktop icon on GitHub only | Clicking through the setup by hand. For all users of a computer |
| 10. Portable | Passed | Automatic: used, moved, used again; read-only folder | |
| 11. Updating | Passed | By script from a made-up 0.2.9: 591 data files unchanged, engine still in use, refused while the app runs. Automatic over the same version | There is no earlier public Windows version to update from |
| 12. Offline | Passed | Automatic: all connections lead nowhere; AI works, the update check says why it cannot | Unplugging the network |
| 13. Failures | Passed | By script in the app: stopped and continued download, missing engine file, damaged model. Automatic in the source: broken connection, wrong checksum, full disk, removed drive, unsupported card | A disk that really is full |
| 14. Clean Windows | Passed for the processor | Bare Windows: install, start, download the engine, LaMa and STTN, uninstall | **An AMD card on a clean computer.** Windows 10. Windows 11 Home or Pro without anything installed |
| 15. Update check | Passed | Automatic with prepared answers: versions, betas, file choice, sizes, missing files, offline, errors, limits, nonsense | A real release, as there is none yet |
| 16. Files | Passed | Automatic: no models, no engine, no names or folders of the builder, licences, version, 64-bit, checksums | |

## Found and fixed on the way

- **Found in real use, not by the tests:** exports lost their last frames, up to about a second, when a video stores its
  sound track before the picture track. All test videos had the picture first. There is a test for the source and one for
  the app now, and both fail with the old code. 0.1.0 has this fault too.
- AI failed for user names with letters outside the system's language.
- PyTorch was compiled again at every start, which made the app 2 to 3% slower than the source version.
- The first fix for that left files in the app's folder; the inspection of the files (test 16) found it.
- Windows were larger than small or strongly scaled screens, and "Preview clip" was then out of view.
- Tools and switches did not react to screen readers.
- The clean-up command stopped with an error for file names with foreign letters.
- The build had taken a library from Git's folder instead of the pinned Python.

## Conclusion

Good enough for a public **beta** that says it was tested on one graphics card. Not yet for a stable release: that needs
other computers, people using it on real screens, and preferably a signature.
