"""Page view on which boxes are drawn, moved and resized."""
from __future__ import annotations

import pymupdf
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

HANDLE = 5.0  # half-size of a resize handle, in screen pixels
MIN_BOX = 5.0  # smallest box kept, in points
BOX_COLOR = QtGui.QColor("#d6336c")
SELECTED_COLOR = QtGui.QColor("#1c7ed6")
CURSORS = {
    "nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor,
    "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
    "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor,
    "e": Qt.SizeHorCursor, "w": Qt.SizeHorCursor,
}


def page_image(page: pymupdf.Page, zoom: float, dpr: float = 1.0) -> QtGui.QImage:
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom * dpr, zoom * dpr), alpha=False)
    image = QtGui.QImage(pix.samples, pix.width, pix.height, pix.stride,
                         QtGui.QImage.Format_RGB888).copy()
    image.setDevicePixelRatio(dpr)
    return image


class Canvas(QtWidgets.QWidget):
    """Shows one page. `boxes` is edited in place; `changed` fires after edits."""

    changed = QtCore.Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.page: pymupdf.Page | None = None
        self.boxes: list[tuple] = []
        self.selected: int | None = None
        self.drag = None
        self._image = None
        self._image_key = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(320, 320)

    def set_page(self, page, boxes):
        self.page, self.boxes = page, boxes if boxes is not None else []
        self.selected = None
        self.drag = None
        self._image_key = None
        self.update()

    # ---- geometry -------------------------------------------------------

    def _geometry(self):
        rect = self.page.rect
        zoom = max(0.05, min((self.width() - 16) / rect.width,
                             (self.height() - 16) / rect.height))
        return zoom, (self.width() - rect.width * zoom) / 2, (self.height() - rect.height * zoom) / 2

    def to_screen(self, x, y) -> QtCore.QPointF:
        zoom, ox, oy = self._geometry()
        return QtCore.QPointF(ox + x * zoom, oy + y * zoom)

    def to_page(self, pos) -> tuple[float, float]:
        zoom, ox, oy = self._geometry()
        rect = self.page.rect
        return (min(max((pos.x() - ox) / zoom, rect.x0), rect.x1),
                min(max((pos.y() - oy) / zoom, rect.y0), rect.y1))

    def _handles(self, box):
        a, b = self.to_screen(box[0], box[1]), self.to_screen(box[2], box[3])
        x0, y0, x1, y1 = a.x(), a.y(), b.x(), b.y()
        xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
        return {"nw": (x0, y0), "n": (xm, y0), "ne": (x1, y0), "e": (x1, ym),
                "se": (x1, y1), "s": (xm, y1), "sw": (x0, y1), "w": (x0, ym)}

    def _hit(self, pos):
        """What is under the pointer: ("resize", handle), ("move", index) or None."""
        if self.selected is not None and self.selected < len(self.boxes):
            for name, (hx, hy) in self._handles(self.boxes[self.selected]).items():
                if abs(pos.x() - hx) <= HANDLE + 2 and abs(pos.y() - hy) <= HANDLE + 2:
                    return ("resize", name)
        px, py = self.to_page(pos)
        zoom, ox, oy = self._geometry()
        rect = self.page.rect
        on_page = (ox <= pos.x() <= ox + rect.width * zoom
                   and oy <= pos.y() <= oy + rect.height * zoom)
        if on_page:
            for i in reversed(range(len(self.boxes))):
                b = self.boxes[i]
                if b[0] <= px <= b[2] and b[1] <= py <= b[3]:
                    return ("move", i)
        return None

    # ---- painting -------------------------------------------------------

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), self.palette().color(QtGui.QPalette.Mid))
        if self.page is None:
            painter.setPen(self.palette().color(QtGui.QPalette.WindowText))
            painter.drawText(self.rect(), Qt.AlignCenter, "Add files, or drop them here")
            return
        zoom, ox, oy = self._geometry()
        dpr = self.devicePixelRatioF()
        key = (id(self.page), round(zoom, 4), dpr)
        if key != self._image_key:
            self._image = page_image(self.page, zoom, dpr)
            self._image_key = key
        painter.drawImage(QtCore.QPointF(ox, oy), self._image)
        painter.setRenderHint(QtGui.QPainter.Antialiasing, False)
        for i, box in enumerate(self.boxes):
            color = SELECTED_COLOR if i == self.selected else BOX_COLOR
            a, b = self.to_screen(box[0], box[1]), self.to_screen(box[2], box[3])
            frame = QtCore.QRectF(a, b).normalized()
            fill = QtGui.QColor(color)
            fill.setAlpha(28)
            painter.fillRect(frame, fill)
            painter.setPen(QtGui.QPen(color, 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(frame)
            if len(self.boxes) > 1:
                font = painter.font()
                font.setBold(True)
                painter.setFont(font)
                painter.drawText(frame.adjusted(5, 2, 0, 0), Qt.AlignLeft | Qt.AlignTop,
                                 str(i + 1))
            if i == self.selected:
                painter.setBrush(QtGui.QColor("white"))
                painter.setPen(QtGui.QPen(color, 1))
                for hx, hy in self._handles(box).values():
                    painter.drawRect(QtCore.QRectF(hx - HANDLE, hy - HANDLE,
                                                   2 * HANDLE, 2 * HANDLE))

    # ---- mouse ----------------------------------------------------------

    def mousePressEvent(self, event):
        if self.page is None or event.button() != Qt.LeftButton:
            return
        pos = event.position()
        hit = self._hit(pos)
        px, py = self.to_page(pos)
        if hit and hit[0] == "resize":
            self.drag = ("resize", hit[1], self.boxes[self.selected])
        elif hit:
            self.selected = hit[1]
            self.drag = ("move", (px, py), self.boxes[self.selected])
        else:
            self.boxes.append((px, py, px, py))
            self.selected = len(self.boxes) - 1
            self.drag = ("new", (px, py), None)
        self.update()

    def mouseMoveEvent(self, event):
        if self.page is None:
            return
        pos = event.position()
        if not self.drag or self.selected is None:
            hit = self._hit(pos)
            if hit and hit[0] == "resize":
                self.setCursor(CURSORS[hit[1]])
            elif hit:
                self.setCursor(Qt.SizeAllCursor)
            else:
                self.setCursor(Qt.CrossCursor)
            return
        mode, info, orig = self.drag
        px, py = self.to_page(pos)
        rect = self.page.rect
        if mode == "new":
            box = (info[0], info[1], px, py)
        elif mode == "move":
            dx = min(max(px - info[0], rect.x0 - orig[0]), rect.x1 - orig[2])
            dy = min(max(py - info[1], rect.y0 - orig[1]), rect.y1 - orig[3])
            box = (orig[0] + dx, orig[1] + dy, orig[2] + dx, orig[3] + dy)
        else:
            x0, y0, x1, y1 = orig
            if "w" in info:
                x0 = px
            if "e" in info:
                x1 = px
            if "n" in info:
                y0 = py
            if "s" in info:
                y1 = py
            box = (x0, y0, x1, y1)
        self.boxes[self.selected] = box
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self.drag or self.selected is None:
            self.drag = None
            return
        self.drag = None
        x0, y0, x1, y1 = self.boxes[self.selected]
        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        if box[2] - box[0] < MIN_BOX or box[3] - box[1] < MIN_BOX:
            del self.boxes[self.selected]
            self.selected = None
        else:
            self.boxes[self.selected] = box
        self.update()
        self.changed.emit()

    # ---- commands -------------------------------------------------------

    def delete_selected(self):
        if self.selected is not None and self.selected < len(self.boxes):
            del self.boxes[self.selected]
        elif len(self.boxes) == 1:
            self.boxes.clear()
        else:
            return
        self.selected = None
        self.update()
        self.changed.emit()

    def replace_boxes(self, boxes):
        self.boxes[:] = boxes
        self.selected = None
        self.update()
        self.changed.emit()
