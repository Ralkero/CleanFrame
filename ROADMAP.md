# Roadmap

## Done

- **Phase 0:** research, hardware checks, architecture.
- **Phase 1:** static masks over a time range, four engines, previews, export, projects.
- **Phase 1.2:** areas that are rendered, kept and reused separately; per-area settings and locks; storage management.
- **Phase 1.3:** Windows installer and portable version, first-launch setup, AI engines managed by the app, update check,
  automatic builds on GitHub.
- **Phase 1.4:** a new window with Qt Quick, chosen after two prototypes. With sound, a lasting queue, exports of a part and many videos at once.
  It is the usual one now. Not released yet.

## Next: a public beta

People use the new window for real work, on real screens and with other computers. Findings come before new features. The classic window stays for at
least one release after that. Ideas are in [docs/ui/UI_FEATURE_BACKLOG.md](docs/ui/UI_FEATURE_BACKLOG.md).

## Then: Phase 2, text

- Find text with RapidOCR or PaddleOCR, across the whole picture or inside a drawn region.
- Group detections over time into captions with their own start and end, listed for review before anything is removed.
- Turn detections into tight masks that include outlines and shadows.
- Try ROSE as a high-quality engine that allows commercial use, and measure it against ProPainter.
- Run the test suite on CachyOS.

## Later

- **Phase 3:** keyframed masks (move, scale, shape) with interpolation.
- **Phase 4:** tracked masks for moving logos and objects, with SAM 2.1 or EfficientTAM, and correction by painting.
- **Phase 5:** shadows and reflections, frequency-aware detail restoration, grain matching.
- **Phase 6:** 10-bit processing inside the engines, faster long jobs.
- **Phase 7:** Linux packages, engines for more graphics cards, a signature for the Windows files, translation.
