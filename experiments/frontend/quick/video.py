"""Draws video on the graphics card inside Qt Quick, straight from the decoder's YUV planes."""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import Property, QObject, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QRhiBuffer,
    QRhiDepthStencilClearValue,
    QRhiGraphicsPipeline,
    QRhiSampler,
    QRhiShaderResourceBinding,
    QRhiShaderStage,
    QRhiTexture,
    QRhiTextureSubresourceUploadDescription,
    QRhiTextureUploadDescription,
    QRhiTextureUploadEntry,
    QRhiVertexInputLayout,
    QRhiViewport,
    QShader,
)
from PySide6.QtQuick import QQuickRhiItem, QQuickRhiItemRenderer

SHADERS = Path(__file__).with_name("shaders")
MODES = {"original": 0, "cleaned": 1, "split": 2, "difference": 3}


def _shader(name: str) -> QShader:
    return QShader.fromSerialized((SHADERS / f"{name}.qsb").read_bytes())


class Renderer(QQuickRhiItemRenderer):
    """Lives on the render thread. ``synchronize`` is the only moment at which both threads stand still."""

    def __init__(self) -> None:
        super().__init__()
        self.pipeline = None
        self.textures: list = []
        self.kind = None
        self.shown = None
        self.uploaded = None
        self.marks = None
        self.mark_stamp = self.mark_uploaded = -1
        self.values = b"\0" * 96
        self.pixels = 1.0

    def initialize(self, _cb) -> None:
        rhi = self.rhi()
        if self.pipeline and self.owner is rhi:
            return
        self.owner = rhi
        self.buffer = rhi.newBuffer(QRhiBuffer.Type.Dynamic, QRhiBuffer.UsageFlag.UniformBuffer, 96)
        self.buffer.create()
        f = QRhiSampler.Filter
        edge = QRhiSampler.AddressMode.ClampToEdge
        self.smooth = rhi.newSampler(f.Linear, f.Linear, getattr(f, "None_", f(0)), edge, edge)
        self.sharp = rhi.newSampler(f.Nearest, f.Nearest, getattr(f, "None_", f(0)), edge, edge)
        self.smooth.create()
        self.sharp.create()
        self.kind = None

    def _prepare(self, kind: tuple) -> None:
        """Textures and pipeline for one kind of video."""
        rhi = self.rhi()
        wide, sizes = kind
        form = QRhiTexture.Format.R16 if wide else QRhiTexture.Format.R8
        self.textures = [rhi.newTexture(form, QSize(*s)) for s in (*sizes, *sizes)]
        self.textures.append(rhi.newTexture(QRhiTexture.Format.RGBA8, QSize(*sizes[0])))
        for t in self.textures:
            t.create()
        stage = QRhiShaderResourceBinding.StageFlag
        both = stage.VertexStage | stage.FragmentStage
        self.bindings = rhi.newShaderResourceBindings()
        self.bindings.setBindings([
            QRhiShaderResourceBinding.uniformBuffer(0, both, self.buffer),
            *(QRhiShaderResourceBinding.sampledTexture(n + 1, stage.FragmentStage, t, self.smooth if n < 6 else self.sharp)
              for n, t in enumerate(self.textures))])
        self.bindings.create()
        p = rhi.newGraphicsPipeline()
        kinds = QRhiShaderStage.Type
        p.setShaderStages([QRhiShaderStage(kinds.Vertex, _shader("video.vert")), QRhiShaderStage(kinds.Fragment, _shader("video.frag"))])
        p.setVertexInputLayout(QRhiVertexInputLayout())
        p.setShaderResourceBindings(self.bindings)
        p.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
        p.setTopology(QRhiGraphicsPipeline.Topology.Triangles)
        if not p.create():
            raise RuntimeError("The video's drawing pipeline could not be made")
        self.pipeline, self.kind, self.uploaded, self.mark_uploaded = p, kind, None, -1

    def synchronize(self, item) -> None:
        self.shown = item.shown
        self.marks, self.mark_stamp = item.marks, item.mark_stamp
        self.pixels = item.window().effectiveDevicePixelRatio() if item.window() else 1.0
        self.state = item.state()

    def render(self, cb) -> None:
        from time import perf_counter

        s, target = self.shown, self.renderTarget()
        size = target.pixelSize()
        black = QColor(10, 12, 16)
        if s is None:
            cb.beginPass(target, black, QRhiDepthStencilClearValue(1.0, 0))
            cb.endPass()
            return
        planes = s.planes
        kind = (s.codec.bits > 8, tuple((p.width, p.height) for p in planes))
        if kind != self.kind:
            self._prepare(kind)
        rhi = self.rhi()
        batch = rhi.nextResourceUpdateBatch()
        if self.uploaded is not s:
            begun = perf_counter()
            form = QImage.Format.Format_Grayscale16 if kind[0] else QImage.Format.Format_Grayscale8
            for n, plane in enumerate((*planes, *s.cleaned)):
                image = QImage(plane.data, plane.width, plane.height, plane.stride, form)
                batch.uploadTexture(self.textures[n], QRhiTextureUploadDescription(
                    QRhiTextureUploadEntry(0, 0, QRhiTextureSubresourceUploadDescription(image))))
            self.uploaded = s
            Stats.uploads.append(1000 * (perf_counter() - begun))
        if self.marks is not None and self.mark_uploaded != self.mark_stamp:
            h, w = self.marks.shape[:2]
            image = QImage(memoryview(self.marks).cast("B"), w, h, w * 4, QImage.Format.Format_RGBA8888)
            batch.uploadTexture(self.textures[6], QRhiTextureUploadDescription(
                QRhiTextureUploadEntry(0, 0, QRhiTextureSubresourceUploadDescription(image))))
            self.mark_uploaded = self.mark_stamp
        zoom, cx, cy, mode, split, opacity, show, gain, view = self.state
        w, h = kind[1][0]
        step = 1 / (zoom * self.pixels)  # Video pixels for each pixel of the screen.
        codec = s.codec
        peak = 65535.0 if kind[0] else 255.0
        black_level, luma, middle, chroma = (v / peak for v in codec._scales())
        self.values = struct.pack("24f", cx - size.width() / 2 * step, cy - size.height() / 2 * step, step, 0,
                                  w, h, size.width(), size.height(), black_level, luma, middle, chroma,
                                  codec.kr, codec.kb, mode, split * size.width(), opacity, *show,
                                  -1.0 if rhi.isYUpInNDC() else 1.0, gain, view, 0)
        batch.updateDynamicBuffer(self.buffer, 0, len(self.values), self.values)
        cb.beginPass(target, black, QRhiDepthStencilClearValue(1.0, 0), batch)
        cb.setGraphicsPipeline(self.pipeline)
        cb.setViewport(QRhiViewport(0, 0, size.width(), size.height()))
        cb.setShaderResources()
        cb.draw(3)
        cb.endPass()


class Stats:
    uploads: list[float] = []


class VideoItem(QQuickRhiItem):
    """``zoom`` is in points of the window for each video pixel, ``centerX`` and ``centerY`` are video pixels."""

    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.shown = self.marks = None
        self.mark_stamp = 0
        self._studio: QObject | None = None
        self._v = {"zoom": 1.0, "centerX": 0.0, "centerY": 0.0, "split": 0.5, "opacity_": 0.5, "gain": 4.0}
        self._mode, self._view = "cleaned", 0
        self._show = (1.0, 1.0, 1.0)
        self.setAlphaBlending(False)
        self.changed.connect(self.update)

    def createRenderer(self):
        self._renderer = Renderer()
        return self._renderer

    def state(self) -> tuple:
        v = self._v
        return v["zoom"], v["centerX"], v["centerY"], MODES[self._mode], v["split"], v["opacity_"], self._show, v["gain"], self._view

    def _fetch(self) -> None:
        s = self._studio
        self.shown, self.marks, self.mark_stamp = s.shown, s.marks.data, s.marks.stamp
        self.update()

    def _get_studio(self):
        return self._studio

    def _set_studio(self, s) -> None:
        if s is not None and s is not self._studio:
            self._studio = s
            s.pictureChanged.connect(self._fetch, Qt.ConnectionType.DirectConnection)
            self._fetch()

    def _number(name):  # noqa: N805
        def read(self) -> float:
            return self._v[name]

        def write(self, value: float) -> None:
            if self._v[name] != value:
                self._v[name] = value
                self.changed.emit()

        return read, write

    def _set_mode(self, m: str) -> None:
        if m != self._mode:
            self._mode = m
            self.changed.emit()

    def _set_view(self, v: int) -> None:
        self._view = v
        self.changed.emit()

    def _set_show(self, v: list) -> None:
        self._show = tuple(float(bool(x)) for x in v)
        self.changed.emit()

    source = Property(QObject, _get_studio, _set_studio, notify=changed)
    zoom = Property(float, *_number("zoom"), notify=changed)
    centerX = Property(float, *_number("centerX"), notify=changed)  # noqa: N815
    centerY = Property(float, *_number("centerY"), notify=changed)  # noqa: N815
    split = Property(float, *_number("split"), notify=changed)
    maskOpacity = Property(float, *_number("opacity_"), notify=changed)  # noqa: N815
    gain = Property(float, *_number("gain"), notify=changed)
    mode = Property(str, lambda self: self._mode, _set_mode, notify=changed)
    maskView = Property(int, lambda self: self._view, _set_view, notify=changed)  # noqa: N815
    show = Property("QVariantList", lambda self: list(self._show), _set_show, notify=changed)
