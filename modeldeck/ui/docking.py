"""Tabs that can be dragged between tab areas (centre <-> right-hand dock), plus a drop zone.

Pages carry their own title / icon / dockable flag as Qt properties, so they keep them wherever they move.
"""
from PySide6.QtCore import QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QTabBar, QTabWidget, QVBoxLayout

from . import icons

MIME = "application/x-modeldeck-tab"
_ALL = []                     # every DockTabWidget, to find where a page currently lives


class DragTabBar(QTabBar):
    dragStarted = Signal()
    dragFinished = Signal()

    def __init__(self):
        super().__init__()
        self._press, self._index = None, -1
        self.setDrawBase(False)          # no stray base line under the tabs

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.position().toPoint()
            self._index = self.tabAt(self._press)
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def mouseMoveEvent(self, e):
        tabs = self.parentWidget()
        if (self._press is not None and self._index >= 0 and isinstance(tabs, DockTabWidget)
                and (e.position().toPoint() - self._press).manhattanLength() > QApplication.startDragDistance() * 2):
            page = tabs.widget(self._index)
            if page is not None and page.property("dockable"):
                self._press = None
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(MIME, b"tab")
                drag.setMimeData(mime)
                drag.setPixmap(self.grab(self.tabRect(self._index)))
                drag.setHotSpot(QPoint(20, 10))
                DockTabWidget.dragging = page
                self.dragStarted.emit()
                drag.exec(Qt.DropAction.MoveAction)
                DockTabWidget.dragging = None
                self.dragFinished.emit()
                return
        super().mouseMoveEvent(e)


class DockTabWidget(QTabWidget):
    """A tab area that accepts tabs dragged from another DockTabWidget."""
    dragging = None
    pagesChanged = Signal()
    dragStarted = Signal()
    dragFinished = Signal()

    def __init__(self, icon_size=15):
        super().__init__()
        self.icon_size = icon_size
        bar = DragTabBar()
        bar.dragStarted.connect(self.dragStarted.emit)
        bar.dragFinished.connect(self.dragFinished.emit)
        self.setTabBar(bar)
        self.setAcceptDrops(True)
        _ALL.append(self)
        self.destroyed.connect(lambda *_: _ALL.remove(self) if self in _ALL else None)

    # ---- pages ----
    def add_page(self, page, title, icon_name, dockable=True, index=-1):
        page.setProperty("tabTitle", title)
        page.setProperty("tabIconName", icon_name)
        page.setProperty("dockable", dockable)
        i = self.insertTab(index, page, title) if index >= 0 else self.addTab(page, title)
        page.setToolTip("")
        self.setTabToolTip(i, "Drag to the right edge to dock it beside the chat" if dockable else "")
        self.refresh_icons()
        return i

    def take(self, page):
        i = self.indexOf(page)
        if i >= 0:
            self.removeTab(i)
            self.refresh_icons()
            self.pagesChanged.emit()
        return page

    def receive(self, page, index=-1):
        src = owner_of(page)
        if src is self:
            return
        if src is not None:
            src.take(page)
        self.add_page(page, page.property("tabTitle"), page.property("tabIconName"), page.property("dockable"), index)
        self.setCurrentWidget(page)
        self.pagesChanged.emit()

    def pages(self):
        return [self.widget(i) for i in range(self.count())]

    def refresh_icons(self):
        icons.clear_tabs(self)
        for i in range(self.count()):
            name = self.widget(i).property("tabIconName")
            if name:
                icons.tab(self, i, name, size=self.icon_size)

    # ---- drops ----
    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME) and DockTabWidget.dragging is not None and self.indexOf(DockTabWidget.dragging) < 0:
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        page = DockTabWidget.dragging
        if page is None:
            return
        at = self.tabBar().tabAt(self.tabBar().mapFrom(self, e.position().toPoint()))
        self.receive(page, at)
        e.acceptProposedAction()


class DropZone(QFrame):
    """Shown at the right edge while a tab is dragged and the settings panel is collapsed."""
    dropped = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setMinimumWidth(110)
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        ic = QLabel()
        icons.set(ic, "columns", "accent", 26)
        lay.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)
        lbl = QLabel("Drop here to\ndock on the right")
        lbl.setObjectName("dim")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lbl)
        lay.addStretch(1)
        self.setProperty("active", False)

    def _set_active(self, on):
        self.setProperty("active", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME) and DockTabWidget.dragging is not None:
            self._set_active(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._set_active(False)

    def dropEvent(self, e):
        self._set_active(False)
        if DockTabWidget.dragging is not None:
            self.dropped.emit(DockTabWidget.dragging)
            e.acceptProposedAction()


def owner_of(page):
    return next((t for t in _ALL if t.indexOf(page) >= 0), None)
