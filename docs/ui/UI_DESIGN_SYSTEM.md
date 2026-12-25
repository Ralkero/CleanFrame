# Design system

One file holds the values: [`src/cleanframe/quick/assets/tokens.json`](../../src/cleanframe/quick/assets/tokens.json). QML, the timeline and the
shader read it. The prototypes keep their own older copy.

## Principles

1. **The video is the only bright thing.** Panels are dark and neutral, without gradients, glow or cards in cards.
2. **Colour means something.** Blue: selected or the one main action. Green: finished. Yellow: attention. Red: paint or
   error. Nothing is coloured for decoration.
3. **Never only colour.** Every state also has a word, a symbol, a height or a pattern.
4. **Show what will happen.** Masks show every pixel that will change. Numbers say what was really done.
5. **A control that cannot work now says why.** Every command knows its reason, and the tooltip shows it.

## Colours

| Token | Value | Use | Contrast on `panel` |
|---|---|---|---:|
| `back` | `#101216` | timeline, fields | |
| `panel` | `#171A20` | bars and side panels | |
| `raised` | `#20252D` | buttons, menus | |
| `viewport` | `#0A0C10` | around the picture | |
| `text` | `#E6EAF0` | text | 14.4 |
| `text2` | `#9DA8B8` | explanations, units | 7.2 |
| `text3` | `#828E9E` | unavailable values, hints | 5.2 |
| `accent` | `#579DFF` | selection, main action, focus | 6.4 |
| `done` | `#42C98A` | finished | 8.3 |
| `warn` | `#E8B45B` | partly finished, unsaved, snapping | 9.2 |
| `error` | `#F0646A` | failed | 5.6 |

Mask colours were checked with simulated colour blindness: the two most similar ones, expansion and feather, stay 17
units apart (CIE 1976) for green-blind, 28 for red-blind and more for blue-blind eyes. They are: paint `#FF5268`, expansion `#FF9A3D`, feather `#FFE04A`, protected `#45D6B0`, other areas `#B78CFF`. The
view "Blend mask" shows the same in black and white.

## Type and space

- Inter, 12 px for controls, 11 px for units and secondary lines, 13 px semibold for the titles of sheets.
- Two densities. Comfortable: controls 26 px, tracks 26 px, padding 12 px. Compact: 22, 21 and 8 px.
- Corners 4 px for controls, 6 px for popups, none for panels. Lines are 1 px.
- Movement only where it explains something: 80 ms for hover, 140 ms for panels. "Less movement" switches it off.

## Icons

[Lucide](https://lucide.dev), ISC licence, as an unchanged font in `src/cleanframe/quick/assets`. `icons.json` names the ones in use. The licence text is beside it. No emoji
anywhere. An icon without words always has a tooltip with its name and its key, and the same name for screen readers.

## Controls

| Control | Rules |
|---|---|
| Main button | One in each region: Export, Preview, Play |
| Icon button | 26 px, 36 px in the tool rail. Selected: `accent` on `accent_dim` |
| Number | Name, slider, field to type in, and an arrow back to the usual value when it differs |
| Focus | A blue frame, on everything the keyboard can reach. Checked by a test for each control |
| Section | Can be closed. Its title still tells the main value |
| Message | At the lower edge of the picture, away by itself after 4 s; errors stay longer |
| Dialog | Only for questions that cannot wait |

## Workspace

| Region | Content |
|---|---|
| Top | File, undo, name and state of the project, graphics card, workspace, panels, search, settings, Export |
| Left | Tools |
| Middle | Picture, with the options of the chosen tool above it |
| Right | Areas, mask, repair, active time, advanced, results. Below them, always in view: preview |
| Bottom | Time, playback, timeline |
| Edge | One line: what the mouse does now or what to do next, the running job, and the queue |

Inspector and timeline can be resized, all panels closed. Five arrangements are ready: Standard, Precision, Timeline, Review
and Minimal. "Reset the layout" is in the workspace menu and in the search, and every command stays reachable by key or search when
its panel is closed.

## Small windows

What gives way first: words beside icons in the top bar, then the slider of the brush and the six comparison buttons (they
become a list), then the picture strip of the timeline, then the lines between tools. Tested from 853 × 432 units, which is a screen of
1280 × 720 at 150 %, to 3840 × 2112. See [FRONTEND_BENCHMARKS.md](FRONTEND_BENCHMARKS.md) for the measurements.

## Words

Short, and what the user sees rather than what the program does: "Clean", "Preview", "Finished", "Not cleaned yet",
"Surroundings". Not: inference, reconstruction pass, cache, dilation, context factor.
