"""Draws the video on the graphics card, straight from the decoder's YUV planes."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Property, QObject, QPoint, QSize, Qt, Signal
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

from .view import PARTS

SHADERS = Path(__file__).with_name("shaders")
UNIFORMS = 4 * (36 + 20 + 4 * PARTS)
AROUND = QColor("#0A0C10")


def _shader(name: str) -> QShader:
    return QShader.fromSerialized((SHADERS / f"{name}.qsb").read_bytes())


def _upload(batch, texture, image: QImage, at: QPoint | None = None, part: tuple | None = None) -> None:
    """A whole picture, one put at ``at``, or only ``part`` (x, y, w, h) of a picture as large as the texture."""
    piece = QRhiTextureSubresourceUploadDescription(image)
    if at:
        piece.setDestinationTopLeft(at)
    if part:
        piece.setSourceTopLeft(QPoint(part[0], part[1]))
        piece.setSourceSize(QSize(part[2], part[3]))
        piece.setDestinationTopLeft(QPoint(part[0], part[1]))
    batch.uploadTexture(texture, QRhiTextureUploadDescription(QRhiTextureUploadEntry(0, 0, piece)))


class Renderer(QQuickRhiItemRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.pipeline = self.owner = self.item = self.kind = None
        self.textures: list = []
        self.uploaded = self.marked = -1

    def initialize(self, _cb) -> None:
        rhi = self.rhi()
        if self.pipeline and self.owner is rhi:
            return
        self.owner = rhi
        self.buffer = rhi.newBuffer(QRhiBuffer.Type.Dynamic, QRhiBuffer.UsageFlag.UniformBuffer, UNIFORMS)
        self.buffer.create()
        f, edge = QRhiSampler.Filter, QRhiSampler.AddressMode.ClampToEdge
        none = getattr(f, "None_", f(0))
        self.smooth = rhi.newSampler(f.Linear, f.Linear, none, edge, edge)
        self.sharp = rhi.newSampler(f.Nearest, f.Nearest, none, edge, edge)
        self.smooth.create()
        self.sharp.create()
        self.kind = None

    def _prepare(self, kind: tuple) -> None:
        """Textures and pipeline for one kind of video."""
        rhi = self.rhi()
        wide, sizes = kind
        form = QRhiTexture.Format.R16 if wide else QRhiTexture.Format.R8
        for t in self.textures:
            t.destroy()
        self.textures = [rhi.newTexture(form, QSize(*s)) for s in (*sizes, *sizes)]
        self.textures.append(rhi.newTexture(QRhiTexture.Format.RGBA8, QSize(*sizes[0])))
        for t in self.textures:
            t.create()
        stage = QRhiShaderResourceBinding.StageFlag
        self.bindings = rhi.newShaderResourceBindings()
        self.bindings.setBindings([
            QRhiShaderResourceBinding.uniformBuffer(0, stage.VertexStage | stage.FragmentStage, self.buffer),
            *(QRhiShaderResourceBinding.sampledTexture(n + 1, stage.FragmentStage, t, self.smooth if n < 6 else
                                                       self.sharp) for n, t in enumerate(self.textures))])
        self.bindings.create()
        p, kinds = rhi.newGraphicsPipeline(), QRhiShaderStage.Type
        p.setShaderStages([QRhiShaderStage(kinds.Vertex, _shader("video.vert")),
                           QRhiShaderStage(kinds.Fragment, _shader("video.frag"))])
        p.setVertexInputLayout(QRhiVertexInputLayout())
        p.setShaderResourceBindings(self.bindings)
        p.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
        p.setTopology(QRhiGraphicsPipeline.Topology.Triangles)
        if not p.create():
            raise RuntimeError("The video's drawing pipeline could not be made")
        self.pipeline, self.kind, self.uploaded, self.marked = p, kind, -1, -1

    def synchronize(self, item) -> None:
        self.item = item

    def render(self, cb) -> None:
        item, target = self.item, self.renderTarget()
        s, size = item.shown, target.pixelSize()
        if s is None or item.studio is None or item.studio.view.info is None:
            cb.beginPass(target, AROUND, QRhiDepthStencilClearValue(1.0, 0))
            cb.endPass()
            if self.textures:  # Nothing is open, so nothing needs to be kept.
                for t in self.textures:
                    t.destroy()
                self.textures, self.kind = [], None
            return
        kind = (s.codec.bits > 8, tuple((p.width, p.height) for p in s.planes))
        if kind != self.kind:
            self._prepare(kind)
        rhi, batch = self.rhi(), self.rhi().nextResourceUpdateBatch()
        if self.uploaded != s.serial:
            form = QImage.Format.Format_Grayscale16 if kind[0] else QImage.Format.Format_Grayscale8
            for texture, plane in zip(self.textures, s.planes, strict=False):
                _upload(batch, texture, QImage(plane.data, plane.width, plane.height, plane.stride, form))
            for rect, copies in s.originals[:PARTS]:
                for n, a in enumerate(copies):
                    sx, sy = (s.codec.sub_x, s.codec.sub_y) if n else (1, 1)
                    _upload(batch, self.textures[3 + n], QImage(memoryview(a).cast("B"), a.shape[1], a.shape[0],
                                                                a.strides[0], form), QPoint(rect.x // sx, rect.y // sy))
            self.uploaded = s.serial
        marks = item.studio.edit.marks
        if marks.data is not None and self.marked != marks.stamp and marks.data.shape[:2] == kind[1][0][::-1]:
            h, w = marks.data.shape[:2]
            image = QImage(memoryview(marks.data).cast("B"), w, h, w * 4, QImage.Format.Format_RGBA8888)
            part = item.take_marked() if self.marked >= 0 else None
            if part is None or part[2]:
                _upload(batch, self.textures[6], image, part=part)
            self.marked = marks.stamp
        peak = 65535.0 if kind[0] else 255.0
        values = item.studio.view.values(
            kind[1][0], tuple(v / peak for v in s.codec._scales()), (s.codec.kr, s.codec.kb),
            -1.0 if rhi.isYUpInNDC() else 1.0, item.studio.edit.colors(), item.studio.edit.marks_shown(),
            s.originals[:PARTS])
        batch.updateDynamicBuffer(self.buffer, 0, len(values), values)
        cb.beginPass(target, AROUND, QRhiDepthStencilClearValue(1.0, 0), batch)
        cb.setGraphicsPipeline(self.pipeline)
        cb.setViewport(QRhiViewport(0, 0, size.width(), size.height()))
        cb.setShaderResources()
        cb.draw(3)
        cb.endPass()
        if item.reported != s.serial:
            item.reported = s.serial
            item.drawn.emit()


class VideoItem(QQuickRhiItem):
    """Shows what ``studio.view`` says. Everything runs on the window's thread; see ``app.py``."""

    drawn = Signal()  # A new frame is on its way to the screen.
    given = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.studio = self.shown = None
        self.reported = -1
        self._marked: tuple | None = (0, 0, 0, 0)  # What changed in the masks since the last drawing; None: all.
        self.setAlphaBlending(False)

    def createRenderer(self):  # noqa: N802
        self._renderer = Renderer()  # Qt does not keep Python's part of it alive.
        return self._renderer

    def take_marked(self) -> tuple | None:
        part, self._marked = self._marked, (0, 0, 0, 0)
        return part

    def _fetch(self) -> None:
        self.shown = self.studio.shown
        self.update()

    def _remarked(self, part: tuple | None) -> None:
        from ..desk.marks import union

        self._marked = None if part is None or self._marked is None else union(self._marked, part)
        self.update()

    def _set(self, studio) -> None:
        if studio is not None and studio is not self.studio:
            self.studio = studio
            direct = Qt.ConnectionType.DirectConnection
            studio.pictureChanged.connect(self._fetch, direct)
            studio.view.changed.connect(self.update, direct)
            studio.view.pointed.connect(self._pointed, direct)
            studio.edit.remarked.connect(self._remarked, direct)
            self.drawn.connect(studio.picture_drawn)
            self._fetch()
            self.given.emit()

    def _pointed(self) -> None:
        if self.studio.view._lens or self.studio.view.lens_tool:
            self.update()

    source = Property(QObject, lambda s: s.studio, _set, notify=given)
