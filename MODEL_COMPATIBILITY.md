# Models and compatibility

Researched on 24 December 2026. "Tested" means run on an RX 9070 XT under Windows 11 with PyTorch 2.15 for ROCm 10.2.

## Included engines (all tested)

| Engine | Licence of code and weights | GPU notes |
|---|---|---|
| OpenCV (Telea) | Apache-2.0 | Processor only |
| [LaMa](https://github.com/advimman/lama) | Apache-2.0 | Uses its own network definition; the published TorchScript file stalled for up to a minute per size |
| [STTN](https://github.com/researchmm/STTN) | MIT; weights as distributed by VSR (Apache-2.0) | Its dilated convolutions hit a 50× slower path in AMD's library, so they are computed in an equivalent form |
| [ProPainter](https://github.com/sczhou/ProPainter) | [NTU S-Lab 1.0](https://github.com/sczhou/ProPainter/blob/main/LICENSE), **non-commercial** | Deformable convolution runs natively on the GPU. Code is downloaded by the user, never bundled |

ProPainter's downloaded Python files run on your computer. They were read before being pinned, only the listed files are
extracted, and a hash check rejects anything that differs. Weights load with PyTorch's `weights_only` mode where
CleanFrame loads them itself (LaMa, STTN).

## Hardware

| Hardware | AI | Tested |
|---|---|---|
| AMD RX 9070 XT (`gfx1201`), Windows 11 | On the graphics card, all models | Yes, from source and in the Windows app |
| AMD RX 9070 | The same package from AMD | No |
| Processors | All models, but only LaMa is practical | Yes, here and in a bare Windows |
| Other AMD cards | AMD offers packages for more of them. An engine could be added | No |
| NVIDIA, Intel | PyTorch has builds for them. An engine could be added | No |

The app offers an engine only for cards it was made for, and calls it working only after a test on that computer.

## Why PyTorch for ROCm

| Route | Finding |
|---|---|
| PyTorch + ROCm, native Windows and Linux | **Chosen.** One code base, AMD's own packages, every operator these models need gave the same result as the processor |
| ONNX Runtime + DirectML | Lacks deformable convolution and 5-D grid sampling, which ProPainter needs. Development has moved to Windows ML |
| ONNX Runtime + ROCm or MIGraphX | Not tried. Every model would need exporting first, and no ONNX version of ProPainter was found |
| Vulkan (ncnn and similar) | Would need every model ported by hand |
| ROCm inside WSL | Not needed once native Windows worked |

## Considered, not included (none of these were run)

| Project | Licence | Last push | Why not now |
|---|---|---|---|
| [Video Subtitle Remover](https://github.com/YaoFANGUK/video-subtitle-remover) | Apache-2.0 | Dec 2026 | A whole application around the same engines plus text detection. Good reference for Phase 2 |
| [E2FGVI](https://github.com/MCG-NKU/E2FGVI) | CC BY-NC 4.0 | Apr 2023 | Older than ProPainter with a similar restriction |
| [IOPaint](https://github.com/Sanster/IOPaint) | Apache-2.0 | archived | Pictures only, no longer maintained |
| [MI-GAN](https://github.com/Picsart-AI-Research/MI-GAN) | MIT | Sep 2026 | Light picture model; LaMa is already fast enough here |
| [DiffuEraser](https://github.com/lixiaowen-xw/DiffuEraser) | Apache-2.0 | Apr 2025 | Diffusion refinement, needs ProPainter's output first, so its restriction still applies |
| [ROSE](https://github.com/Kunbyte-AI/ROSE) | Apache-2.0 | Oct 2025 | **Best candidate for a commercially usable high-quality engine.** Built on Wan 2.1 1.3B; also removes shadows |
| [VOID](https://github.com/Netflix/void-model) | Apache-2.0 | Jun 2026 | Strong object removal, but a much larger model; may not fit 16 GB |
| [VACE 1.3B](https://github.com/ali-vilab/VACE) | Apache-2.0 | Oct 2025 | General editing model; less faithful to the real background |
| [MiniMax-Remover](https://github.com/zibojia/MiniMax-Remover) | No code licence; weights CC BY-NC 4.0 | Jul 2025 | Fast, but the licence is worse than ProPainter's |
| [SAM 2.1](https://github.com/facebookresearch/sam2) / [EfficientTAM](https://github.com/yformer/EfficientTAM) | Apache-2.0 | 2026 / 2025 | Planned for tracked masks |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) / [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) | Apache-2.0 | Dec 2026 | Planned for text detection |
