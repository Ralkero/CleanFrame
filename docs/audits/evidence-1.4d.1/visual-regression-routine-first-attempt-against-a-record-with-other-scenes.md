# Visual regression, routine, CleanFrame 0.4.0-preview.4

2026-12-27 14:37, Windows-11-10.0.26300-SP0, GPU: AMD Radeon RX 9070 XT, PyTorch 2.15.0+rocm10.2.0

- cases run: 64 of 64 planned
- exact checks failed: 0
- engines not run: none
- cases that could not run: 0
- exact checks: passed
- historical comparison: INCOMPLETE, 40 of 64 cases were judged
- baseline: results.json, made 2026-12-27 02:52 with CleanFrame 0.4.0-preview.2 on AMD Radeon RX 9070 XT
- judged against the baseline: 40 of 64 planned cases
- worse than the baseline allows: 0
- planned and not in the baseline: 24
- planned, in the baseline and not measured in this run: 0
- in the baseline, made on other hardware, not judged: 0
- in the baseline and not planned in this run: 24
- largest difference between repeated runs: not measured (one run each)

## Planned and not in the baseline

- gradual_fade/lama/270p
- gradual_fade/opencv/270p
- gradual_fade/propainter/270p
- gradual_fade/sttn/270p
- hair_strands/lama/270p
- hair_strands/opencv/270p
- hair_strands/propainter/270p
- hair_strands/sttn/270p
- lines_through_text/lama/270p
- lines_through_text/opencv/270p
- lines_through_text/propainter/270p
- lines_through_text/sttn/270p
- live_texture/lama/270p
- live_texture/opencv/270p
- live_texture/propainter/270p
- live_texture/sttn/270p
- moving_fabric/lama/270p
- moving_fabric/opencv/270p
- moving_fabric/propainter/270p
- moving_fabric/sttn/270p
- small_letters/lama/270p
- small_letters/opencv/270p
- small_letters/propainter/270p
- small_letters/sttn/270p

## In the baseline and not planned in this run

- fabric/lama/270p
- fabric/opencv/270p
- fabric/propainter/270p
- fabric/sttn/270p
- fade/lama/270p
- fade/opencv/270p
- fade/propainter/270p
- fade/sttn/270p
- hair/lama/270p
- hair/opencv/270p
- hair/propainter/270p
- hair/sttn/270p
- letters/lama/270p
- letters/opencv/270p
- letters/propainter/270p
- letters/sttn/270p
- linework/lama/270p
- linework/opencv/270p
- linework/propainter/270p
- linework/sttn/270p
- textured/lama/270p
- textured/opencv/270p
- textured/propainter/270p
- textured/sttn/270p

## Numbers

| case | psnr | ssim | untouched_psnr | error | edge_error | flicker | warp_error | cut_leak_percent | outside_luma | outside_colour | protected_luma | scale | window | frames_per_second | vram_gb | ram_gb |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| big_logo/lama/270p | 17.29 | 0.71 | 7.47 | 22.824 | 4.277 | 4.781 | 3.876 | – | 0 | 0 | – | 1.0 | 8 | 51.81 | 0.53 | 1.78 |
| big_logo/opencv/270p | 16.23 | 0.6744 | 7.47 | 24.132 | 4.047 | 2.929 | 1.749 | – | 0 | 0 | – | 1.0 | 8 | 161.86 | 0.0 | 0.75 |
| big_logo/propainter/270p | 17.22 | 0.7171 | 7.47 | 21.971 | 3.877 | 3.074 | 1.86 | – | 0 | 0 | – | 1.0 | 80 | 10.34 | 0.6 | 2.24 |
| big_logo/sttn/270p | 16.89 | 0.6599 | 7.47 | 24.263 | 5.522 | 3.235 | 2.257 | – | 0 | 0 | – | 1.0 | 100 | 22.03 | 0.98 | 1.84 |
| fast_camera/lama/270p | 16.15 | 0.7257 | 9.56 | 22.228 | 6.583 | 15.579 | 7.253 | – | 0 | 0 | – | 1.0 | 8 | 55.18 | 0.58 | 1.77 |
| fast_camera/opencv/270p | 15.89 | 0.7032 | 9.56 | 21.681 | 6.118 | 14.108 | 3.188 | – | 0 | 0 | – | 1.0 | 8 | 185.95 | 0.0 | 0.75 |
| fast_camera/propainter/270p | 21.91 | 0.833 | 9.56 | 10.607 | 4.156 | 11.757 | 3.845 | – | 0 | 0 | – | 1.0 | 80 | 10.97 | 0.71 | 2.24 |
| fast_camera/sttn/270p | 16.75 | 0.7144 | 9.56 | 21.319 | 5.758 | 14.881 | 4.659 | – | 0 | 0 | – | 1.0 | 100 | 12.81 | 0.98 | 1.88 |
| flat_colour/lama/270p | 32.91 | 0.9814 | 8.57 | 3.866 | 2.704 | 0.39 | 0.342 | – | 0 | 0 | – | 1.0 | 8 | 1.88 | 0.58 | 1.74 |
| flat_colour/opencv/270p | 30.14 | 0.9825 | 8.57 | 2.456 | 0.585 | 0.378 | 0.267 | – | 0 | 0 | – | 1.0 | 8 | 192.55 | 0.0 | 0.73 |
| flat_colour/propainter/270p | 34.43 | 0.9857 | 8.57 | 1.9 | 1.202 | 0.681 | 0.596 | – | 0 | 0 | – | 1.0 | 80 | 5.03 | 0.7 | 2.51 |
| flat_colour/sttn/270p | 33.83 | 0.9789 | 8.57 | 2.813 | 1.721 | 0.304 | 0.242 | – | 0 | 0 | – | 1.0 | 100 | 10.51 | 0.98 | 1.88 |
| gradual_fade/lama/270p | 19.07 | 0.6738 | 9.73 | 19.068 | 9.045 | 8.388 | 7.022 | – | 0 | 0 | – | 1.0 | 8 | 57.86 | 0.58 | 1.78 |
| gradual_fade/opencv/270p | 15.28 | 0.5731 | 9.73 | 27.633 | 10.565 | 6.7 | 4.369 | – | 0 | 0 | – | 1.0 | 8 | 183.46 | 0.0 | 0.75 |
| gradual_fade/propainter/270p | 17.41 | 0.655 | 9.73 | 21.162 | 8.974 | 7.108 | 4.936 | – | 0 | 0 | – | 1.0 | 80 | 11.43 | 0.71 | 2.24 |
| gradual_fade/sttn/270p | 16.52 | 0.6116 | 9.73 | 24.079 | 10.064 | 7.445 | 5.039 | – | 0 | 0 | – | 1.0 | 100 | 13.06 | 0.98 | 1.86 |
| hair_strands/lama/270p | 18.34 | 0.7068 | 10.17 | 17.388 | 7.162 | 14.043 | 7.317 | – | 0 | 0 | – | 1.0 | 8 | 38.68 | 0.72 | 1.75 |
| hair_strands/opencv/270p | 17.41 | 0.4128 | 10.17 | 22.941 | 12.05 | 13.135 | 2.953 | – | 0 | 0 | – | 1.0 | 8 | 171.88 | 0.0 | 0.75 |
| hair_strands/propainter/270p | 18.93 | 0.7046 | 10.17 | 17.16 | 6.943 | 12.137 | 4.972 | – | 0 | 0 | – | 1.0 | 80 | 8.04 | 0.85 | 2.53 |
| hair_strands/sttn/270p | 18.22 | 0.6846 | 10.17 | 18.131 | 7.957 | 11.982 | 4.094 | – | 0 | 0 | – | 1.0 | 100 | 12.42 | 0.98 | 1.9 |
| hard_cut/lama/270p | 22.62 | 0.8552 | 8.86 | 8.991 | 3.352 | 4.626 | 2.728 | 0.227 | 0 | 0 | – | 1.0 | 8 | 57.75 | 0.58 | 1.76 |
| hard_cut/opencv/270p | 19.31 | 0.8395 | 8.86 | 11.956 | 4.046 | 4.523 | 1.381 | 1.963 | 0 | 0 | – | 1.0 | 8 | 109.12 | 0.0 | 0.75 |
| hard_cut/propainter/270p | 21.84 | 0.856 | 8.86 | 9.51 | 3.334 | 4.484 | 1.871 | 0.171 | 0 | 0 | – | 1.0 | 80 | 9.69 | 0.65 | 2.24 |
| hard_cut/sttn/270p | 20.49 | 0.8159 | 8.86 | 11.292 | 4.347 | 5.344 | 1.848 | 0.087 | 0 | 0 | – | 1.0 | 100 | 11.73 | 0.86 | 1.84 |
| lines_through_text/lama/270p | 13.27 | 0.5071 | 7.48 | 30.486 | 16.25 | 15.588 | 8.657 | – | 0 | 0 | – | 1.0 | 8 | 51.57 | 0.54 | 1.76 |
| lines_through_text/opencv/270p | 12.4 | 0.2625 | 7.48 | 42.831 | 28.465 | 11.105 | 4.388 | – | 0 | 0 | – | 1.0 | 8 | 172.28 | 0.0 | 0.74 |
| lines_through_text/propainter/270p | 13.66 | 0.4359 | 7.48 | 27.46 | 15.685 | 9.134 | 2.411 | – | 0 | 0 | – | 1.0 | 80 | 9.68 | 0.69 | 2.54 |
| lines_through_text/sttn/270p | 13.49 | 0.4313 | 7.48 | 28.334 | 15.364 | 8.364 | 1.592 | – | 0 | 0 | – | 1.0 | 100 | 9.0 | 0.98 | 1.87 |
| live_texture/lama/270p | 21.74 | 0.8306 | 9.37 | 11.268 | 4.578 | 6.617 | 4.249 | – | 0 | 0 | – | 1.0 | 8 | 56.81 | 0.58 | 1.75 |
| live_texture/opencv/270p | 16.84 | 0.7102 | 9.37 | 16.649 | 4.585 | 6.21 | 2.704 | – | 0 | 0 | – | 1.0 | 8 | 184.65 | 0.0 | 0.75 |
| live_texture/propainter/270p | 21.79 | 0.8473 | 9.37 | 9.467 | 3.089 | 5.785 | 2.693 | – | 0 | 0 | – | 1.0 | 80 | 11.02 | 0.71 | 2.32 |
| live_texture/sttn/270p | 20.14 | 0.8042 | 9.37 | 12.17 | 4.132 | 7.113 | 3.124 | – | 0 | 0 | – | 1.0 | 100 | 12.83 | 0.98 | 1.86 |
| moving_background/lama/270p | 18.44 | 0.648 | 10.01 | 19.262 | 5.689 | 10.949 | 7.34 | – | 0 | 0 | – | 1.0 | 8 | 56.99 | 0.58 | 1.78 |
| moving_background/opencv/270p | 16.01 | 0.6268 | 10.01 | 22.143 | 4.852 | 9.396 | 2.243 | – | 0 | 0 | – | 1.0 | 8 | 153.25 | 0.0 | 0.75 |
| moving_background/propainter/270p | 18.32 | 0.6845 | 10.01 | 16.464 | 3.468 | 9.075 | 3.768 | – | 0 | 0 | – | 1.0 | 80 | 11.35 | 0.71 | 2.24 |
| moving_background/sttn/270p | 17.62 | 0.6314 | 10.01 | 18.894 | 4.714 | 10.321 | 4.1 | – | 0 | 0 | – | 1.0 | 100 | 12.9 | 0.98 | 1.85 |
| moving_fabric/lama/270p | 20.77 | 0.4326 | 10.73 | 18.349 | 11.925 | 10.513 | 9.362 | – | 0 | 0 | – | 1.0 | 8 | 56.57 | 0.49 | 1.77 |
| moving_fabric/opencv/270p | 21.59 | 0.2085 | 10.73 | 17.731 | 13.645 | 7.433 | 2.544 | – | 0 | 0 | – | 1.0 | 8 | 189.19 | 0.0 | 0.75 |
| moving_fabric/propainter/270p | 21.29 | 0.2355 | 10.73 | 18.038 | 12.974 | 8.397 | 5.497 | – | 0 | 0 | – | 1.0 | 80 | 11.18 | 0.58 | 2.24 |
| moving_fabric/sttn/270p | 21.66 | 0.1991 | 10.73 | 17.722 | 13.136 | 8.114 | 3.953 | – | 0 | 0 | – | 1.0 | 100 | 22.15 | 0.98 | 1.82 |
| overlapping/lama/270p | 20.03 | 0.9058 | 8.6 | 11.073 | 4.081 | 3.191 | 2.502 | – | 0 | 0 | – | 1.0 | 8 | 30.02 | 0.59 | 1.81 |
| overlapping/opencv/270p | 17.2 | 0.8467 | 8.6 | 15.382 | 3.818 | 2.411 | 1.435 | – | 0 | 0 | – | 1.0 | 8 | 111.79 | 0.0 | 0.78 |
| overlapping/propainter/270p | 17.23 | 0.8742 | 8.6 | 13.48 | 3.709 | 2.926 | 1.836 | – | 0 | 0 | – | 1.0 | 80 | 5.63 | 0.7 | 2.24 |
| overlapping/sttn/270p | 18.64 | 0.8647 | 8.6 | 11.686 | 5.175 | 2.639 | 1.738 | – | 0 | 0 | – | 1.0 | 100 | 12.18 | 0.98 | 1.88 |
| protected/lama/270p | 19.56 | 0.8091 | 8.44 | 17.546 | 8.578 | 4.321 | 3.804 | – | 0 | 0 | 0 | 1.0 | 8 | 43.68 | 0.69 | 1.79 |
| protected/opencv/270p | 15.38 | 0.7125 | 8.44 | 27.148 | 11.691 | 3.526 | 2.382 | – | 0 | 0 | 0 | 1.0 | 8 | 172.87 | 0.0 | 0.76 |
| protected/propainter/270p | 19.88 | 0.8322 | 8.44 | 14.353 | 6.987 | 3.252 | 2.144 | – | 0 | 0 | 0 | 1.0 | 80 | 8.31 | 0.73 | 2.22 |
| protected/sttn/270p | 15.9 | 0.7031 | 8.44 | 25.235 | 19.302 | 3.512 | 2.601 | – | 0 | 0 | 0 | 1.0 | 100 | 21.43 | 0.98 | 1.87 |
| saturated_cuts/lama/270p | 20.99 | 0.9142 | 8.87 | 8.334 | 3.719 | 3.463 | 2.176 | 1.786 | 0 | 0 | – | 1.0 | 8 | 58.89 | 0.58 | 1.77 |
| saturated_cuts/opencv/270p | 14.75 | 0.8329 | 8.87 | 17.769 | 3.312 | 6.221 | 3.463 | 7.894 | 0 | 0 | – | 1.0 | 8 | 186.49 | 0.0 | 0.75 |
| saturated_cuts/propainter/270p | 20.32 | 0.9078 | 8.87 | 7.175 | 2.46 | 3.535 | 1.863 | 1.843 | 0 | 0 | – | 1.0 | 80 | 8.9 | 0.42 | 2.32 |
| saturated_cuts/sttn/270p | 16.54 | 0.8734 | 8.87 | 13.181 | 3.483 | 5.201 | 2.445 | 6.196 | 0 | 0 | – | 1.0 | 100 | 12.84 | 0.49 | 1.85 |
| several_areas/lama/270p | 19.94 | 0.7401 | 9.7 | 14.531 | 5.385 | 5.239 | 4.416 | – | 0 | 0 | – | 1.0 | 8 | 22.7 | 0.53 | 1.78 |
| several_areas/opencv/270p | 16.31 | 0.6925 | 9.7 | 21.387 | 6.086 | 4.47 | 3.121 | – | 0 | 0 | – | 1.0 | 8 | 99.98 | 0.0 | 0.75 |
| several_areas/propainter/270p | 25.58 | 0.8571 | 9.7 | 7.379 | 3.556 | 3.646 | 2.331 | – | 0 | 0 | – | 1.0 | 80 | 4.1 | 0.6 | 2.24 |
| several_areas/sttn/270p | 23.09 | 0.7987 | 9.7 | 10.317 | 4.902 | 4.501 | 3.024 | – | 0 | 0 | – | 1.0 | 100 | 6.82 | 0.98 | 1.85 |
| small_letters/lama/270p | 20.61 | 0.778 | 8.9 | 13.186 | 7.783 | 3.502 | 3.228 | – | 0 | 0 | – | 1.0 | 8 | 54.08 | 0.57 | 1.76 |
| small_letters/opencv/270p | 16.84 | 0.6506 | 8.9 | 19.504 | 8.013 | 2.49 | 2.068 | – | 0 | 0 | – | 1.0 | 8 | 211.97 | 0.0 | 0.75 |
| small_letters/propainter/270p | 21.99 | 0.8383 | 8.9 | 10.544 | 5.361 | 2.511 | 1.936 | – | 0 | 0 | – | 1.0 | 80 | 10.34 | 0.59 | 2.24 |
| small_letters/sttn/270p | 18.66 | 0.7265 | 8.9 | 16.115 | 7.176 | 2.521 | 1.823 | – | 0 | 0 | – | 1.0 | 100 | 22.59 | 0.98 | 1.83 |
| translucent/lama/270p | 14.88 | 0.6335 | 14.22 | 30.355 | 5.92 | 13.098 | 9.225 | – | 0 | 0 | – | 1.0 | 8 | 56.87 | 0.52 | 1.76 |
| translucent/opencv/270p | 13.71 | 0.5212 | 14.22 | 34.748 | 4.722 | 8.711 | 3.608 | – | 0 | 0 | – | 1.0 | 8 | 199.94 | 0.0 | 0.75 |
| translucent/propainter/270p | 14.16 | 0.6214 | 14.22 | 31.912 | 4.16 | 9.612 | 5.028 | – | 0 | 0 | – | 1.0 | 80 | 10.88 | 0.59 | 2.24 |
| translucent/sttn/270p | 13.76 | 0.5321 | 14.22 | 34.318 | 6.341 | 9.564 | 4.222 | – | 0 | 0 | – | 1.0 | 100 | 22.09 | 0.98 | 1.82 |
