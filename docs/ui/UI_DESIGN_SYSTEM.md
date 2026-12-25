# Design system

One file holds the values: [`experiments/frontend/assets/tokens.json`](../../experiments/frontend/assets/tokens.json).
Both prototypes read it, so a changed colour changes both.

## Principles

1. **The video is the only bright thing.** Panels are dark and neutral, without gradients, glow or cards in cards.
2. **Colour means something.** Blue: selected or the one main action. Green: finished. Yellow: attention. Red: paint or
   error. Nothing is coloured for decoration.
3. **Never only colour.** Every state also has a word, a symbol, a height or a pattern.
4. **Show what will happen.** Masks show every pixel that will change. Numbers say what was really done.
5. **Controls that do not work are not shown as if they did.** Ideas carry the word "concept".

## Colours

| Token | Value | Use | Contrast on `panel` |
|---|---|---|---:|
| `back` | `#101216` | timeline, fields | |
| `panel` | `#171A20` | bars and side panels | |
| `raised` | `#20252D` | buttons, menus | |
| `viewport` | `#0A0C10` | around the picture | |
| `text` | `#E6EAF0` | text | 14.4 |
| `text2` | `#9DA8B8` | explanations, units | 7.2 |
| `text3` | `#768293` | unavailable values | 4.5 |
| `accent` | `#579DFF` | selection, main action, focus | 6.4 |
| `done` | `#42C98A` | finished | 8.3 |
| `warn` | `#E8B45B` | partly finished, unsaved, snapping | 9.2 |
| `error` | `#F0646A` | failed | 5.6 |

Mask colours were checked with simulated colour blindness: the two most similar ones, expansion and feather, stay 17
units apart (CIE 1976) for green-blind, 28 for red-blind and more for blue-blind eyes. They are: paint `#FF5268`, expansion `#FF9A3D`, feather `#FFE04A`, protected `#45D6B0`, other areas `#B78CFF`. The
view "Blend mask" shows the same in black and white.

## Type and space

- Inter, 12.5 px for controls, 11 px for units and secondary lines, 14 px semibold for section titles.
- Two densities. Comfortable: controls 26 px, tracks 26 px, padding 12 px. Compact: 22, 21 and 8 px.
- Corners 4 px for controls, 6 px for popups, none for panels. Lines are 1 px.
- Movement only where it explains something: 80 ms for hover, 140 ms for panels.

## Icons

[Lucide](https://lucide.dev), ISC licence, as a font in `assets/lucide.ttf`. The licence text is beside it. No emoji
anywhere. An icon without words always has a tooltip with its name and its key, and the same name for screen readers.

## Controls

| Control | Rules |
|---|---|
| Main button | One in each region: Export, Preview, Play |
| Icon button | 26 px, 36 px in the tool rail. Selected: `accent` on `accent_dim` |
| Number | Name, slider, field to type in. Double-click on the name restores the usual value (Rust) |
| Section | Can be closed. Its title still tells the main value |
| Message | At the lower edge of the picture, away by itself after 4 s; errors stay longer |
| Dialog | Only for questions that cannot wait |

## Workspace

| Region | Content |
|---|---|
| Top | File, undo, name and state of the project, search, layout, Export |
| Left | Tools |
| Middle | Picture, with the options of the chosen tool above it |
| Right | Areas, settings, what gets changed, results; second page for running and past jobs |
| Bottom | Time, playback, timeline |
| Edge | One line: what the mouse does now, and the state of the AI engine |

All panels can be resized and closed (F6, F7, F8). Five arrangements are ready in the Rust window: Standard (Ctrl+1),
Precision, Timeline, Review and Minimal (Ctrl+5). "Reset the layout" is in the layout menu and in the search, and every
command stays reachable by key or search when its panel is closed.

## Words

Short, and what the user sees rather than what the program does: "Clean", "Preview", "Finished", "Not cleaned yet",
"Surroundings". Not: inference, reconstruction pass, cache, dilation, context factor.
