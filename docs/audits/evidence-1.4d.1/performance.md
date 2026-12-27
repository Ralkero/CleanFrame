| What | 0.4.0-preview.3 (audited) | 0.4.0-preview.4 | Change | Why, where it changed |
|---|---:|---:|---:|---|
| Application startup: until the window is there (5 starts after the first, median) | 1.84 s | 1.84 s | -0 % |  |
| Opening a 4K video: until its first picture is shown, from the start of the program (same 5 starts) | 2.74 s | 2.73 s | -0 % |  |
| Frame stepping at 4K (29 steps after the first, median) | 5.77 ms | 5.57 ms | -3 % |  |
| Random seeking at 4K (30 jumps, median) | 91.5 ms | 96.3 ms | +5 % |  |
| Random seeking at 4K (slowest of 30) | 155 ms | 157 ms | +1 % |  |
| Cached preview lookup: showing a finished frame, 1080p | 111 ms | 115 ms | +4 % |  |
| Quick check of one frame, 1080p, basic fill | 154 ms | 158 ms | +3 % |  |
| Which results count (240 frames), usual input | 6.16 ms | 6.30 ms | +2 % |  |
| Which results count (240 frames), strict input | 6.45 ms | 8.85 ms | +37 % | reads how each result was made |
| Queue: saving the list with 1 job | 10.5 ms | 11.2 ms | +7 % |  |
| Queue: adding a job with its copy of the project | 21.1 ms | 27.9 ms | +33 % | the copy is written to the folder of the queue and flushed to disk |
| Queue: saving the list with 60 jobs | 17.9 ms | 21.9 ms | +22 % |  |
| Queue recovery: taking over 60 jobs after a crash | 68.7 ms | 103 ms | +50 % | every copy is read and its checksum compared |
| Queue migration: 60 jobs in the format of 0.4.0-preview.3, once | not in that version  | 1268 ms |  | once per list: 60 copies are read, described and written to disk |
| Full 4K export, 480 frames, H.264 (median of 3) | 21.6 s | 22.5 s | +4 % |  |
| … of which checking the finished file and naming it | 1.70 s | 2.63 s | +55 % | the file is decoded to learn the order of its pictures |
| … peak memory of the process | 2226 MB | 2233 MB | +0 % |  |
| Partial 4K export, 120 frames (median of 3) | 6.56 s | 6.92 s | +5 % |  |
| … of which checking the finished file and naming it | 0.82 s | 1.11 s | +35 % | the file is decoded to learn the order of its pictures |
| … peak memory of the process | 2239 MB | 2229 MB | -0 % |  |
| Report: collecting what a job did (200 frames, 65 stand-ins) | 2.37 ms | 1.99 ms | -16 % |  |
| Report: making it | 0.02 ms | 0.02 ms | +8 % |  |
| Report as text | 0.09 ms | 0.14 ms | +58 % |  |
| Report as JSON | 1.18 ms | 0.95 ms | -19 % |  |
| Report as JSON with the uncut lists (65 exceptional records in 2 lists) | not in that version  | 2.27 ms |  |  |
| Collecting and writing the uncut lists with the job | not in that version  | 4.53 ms |  |  |
| STTN, 1080p, 48 frames: time (one run) | 33.9 s | 33.9 s | +0 % |  |
| STTN, 1080p, 48 frames: peak system memory | 3351 MB | 3053 MB | -9 % |  |
| STTN, 1080p, 48 frames: peak graphics memory in use | 2.08 GB | 2.08 GB | +0 % |  |
| STTN, 1080p, 48 frames: peak graphics memory reserved | 2.95 GB | 2.95 GB | +0 % |  |
| ProPainter, 4K, 24 frames: time (one run) | 42.7 s | 32.0 s | -25 % |  |
| ProPainter, 4K, 24 frames: peak system memory | 3552 MB | 3558 MB | +0 % |  |
| ProPainter, 4K, 24 frames: peak graphics memory in use | 6.39 GB | 6.39 GB | +0 % |  |
| ProPainter, 4K, 24 frames: peak graphics memory reserved | 9.12 GB | 9.12 GB | +0 % |  |
| Window with a 4K video open, idle: memory | 759 MB | 769 MB | +1 % |  |
| Window with a 4K video open, idle: graphics memory | 122 MB | 120 MB | -2 % |  |
