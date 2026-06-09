"""Scrollable case list widget with tagging status badges."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QListWidget, QListWidgetItem,
    QLabel, QHBoxLayout, QSizePolicy,
)
from PyQt6.QtGui import QFont

STATUS_ICONS = {
    "untagged": "🔴",
    "in_progress": "🟡",
    "tagged": "🟢",
}

STYLE = """
QListWidget {
    background-color: #16213e;
    border: none;
    color: #c8c8d0;
    font-size: 12px;
}
QListWidget::item {
    padding: 6px 8px;
    border-bottom: 1px solid #1a1a2e;
}
QListWidget::item:selected {
    background-color: #e94560;
    color: #ffffff;
}
QListWidget::item:hover {
    background-color: #1f2f5a;
}
"""


class CaseListWidget(QWidget):
    case_selected = pyqtSignal(str)  # emits case_id

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        header = QLabel("PATIENT CASES")
        header.setFont(QFont("Consolas", 9))
        header.setStyleSheet("color: #888; padding: 4px 8px; letter-spacing: 1px;")
        layout.addWidget(header)

        self._list = QListWidget()
        self._list.setStyleSheet(STYLE)
        self._list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        layout.addWidget(self._list)

        self._case_ids: list[str] = []

    def populate(self, cases: list[dict]) -> None:
        """Populate from list of case records."""
        self._list.clear()
        self._case_ids = []
        for case in cases:
            cid = case["case_id"]
            status = case.get("tag_status", "untagged")
            icon = STATUS_ICONS.get(status, "🔴")
            item = QListWidgetItem(f"{icon}  {cid}")
            item.setData(Qt.ItemDataRole.UserRole, cid)
            self._list.addItem(item)
            self._case_ids.append(cid)

    def update_status(self, case_id: str, status: str) -> None:
        """Update badge for a single case."""
        icon = STATUS_ICONS.get(status, "🔴")
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == case_id:
                item.setText(f"{icon}  {case_id}")
                break

    def select_case(self, case_id: str) -> None:
        for i in range(self._list.count()):
            item = self._list.item(i)
            if item.data(Qt.ItemDataRole.UserRole) == case_id:
                self._list.setCurrentItem(item)
                break

    def _on_selection_changed(self, current, previous) -> None:
        if current is None:
            return
        cid = current.data(Qt.ItemDataRole.UserRole)
        if cid:
            self.case_selected.emit(cid)

    def selected_case_id(self) -> str | None:
        item = self._list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None
