# Known issues and limits

## Not tested

- **Linux, including CachyOS.** Dependencies resolve for it, and nothing in the code is known to be Windows-only, but it
  has never been run there.
- Any graphics card other than the RX 9070 XT.
- The 0.2 window on a real screen. Its tests and the 4K workflow ran with the window drawn off screen.
- Videos longer than a few minutes. Matching results with a 6,190 frame project was measured, but not rendering one.
- A disk that really fills up. The tests only pretend that it is full.
- Moving the results folder to another physical drive.
- Two CleanFrame windows working on the same project at the same time.
- Real downloaded videos with burnt-in captions. Quality was measured on real footage with a caption added by a test
  tool, because that is the only way to know the true background.

## Limits

- **Masks do not move.** Something that travels across the picture needs a painted area that covers its whole path.
- **A background that is never visible has to be invented.** On a still shot with a permanent logo there is nothing to
  restore, and every engine guesses. The same goes for a camera that only moves along the line of the text. Look closely
  at faces, hands and lettering, and preview before exporting.
- **Large painted areas** need more memory. CleanFrame then uses fewer frames at a time, and after that a lower working
  resolution, which looks softer. The panel says when resolution was lowered.
- **The first use of each picture size is slow** while AMD's library tunes itself. The app shows a message. The result is
  kept, so it happens once per size. Every start of the app also spends about 10 s loading GPU libraries in the background.
- **10-bit and HDR video:** untouched parts keep their full precision, but the engines work in 8 bits, so repaired areas
  could show banding in smooth gradients. PQ and HLG video has only been tested with generated clips.
- **10-bit H.265 on the processor is slow** (about 17 frames per second at 1080p), because the encoder bundled with PyAV
  is built without its fast code paths. "H.265 on the AMD GPU" also handles 10-bit, but it drops
  HDR10 brightness hints. The app says so when that applies.
- **Other programs that use graphics memory** (games, many browser tabs) leave less for CleanFrame. It measures this when
  a job starts, not during it.
- **Film grain** is not recreated in repaired areas, which can look cleaner than their surroundings.
- **No sound during playback** in the app. Exports have the original sound.
- **Dolby Vision** data is dropped on export, with a warning. Image subtitles cannot go into MP4; choose MKV.
- Cancelling can take several seconds, because a running GPU step cannot be interrupted. After 12 s the engine is
  restarted; finished frames are kept.

- **Finished results take up space until you clear them.** Nothing is deleted automatically. See More → Storage.
- **Previews render a little more than you see**, up to one run of frames past each end, so that later previews join
  without a seam. Overlapping frames are rendered and stored twice.
- **The working resolution is chosen on an area's first preview**, from the graphics memory that is free then. If other
  programs were using it, clear the area's results and preview again to have it chosen afresh.
- **Areas that touch** are rendered again where both are active, once. Lock an area to prevent that; the other one is
  then blended over it.

## Licence

- **ProPainter (High quality) may not be used commercially** without its authors' permission. LaMa and STTN may.
