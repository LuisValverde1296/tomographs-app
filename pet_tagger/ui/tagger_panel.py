"""Right panel: tagger form for scan quality, tumor presence, histology, etc."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea,
    QLabel, QRadioButton, QButtonGroup, QCheckBox,
    QComboBox, QSlider, QPlainTextEdit, QPushButton,
    QFrame, QSizePolicy, QGroupBox,
)

from core.auto_label import HISTOLOGY_LABELS
from core.tag_store import TagStore, tag_status


LABEL_STYLE = "color: #9ca3af; font-size: 11px; margin-top: 6px;"
GROUP_STYLE = """
QGroupBox {
    color: #9ca3af;
    border: 1px solid #2a3a5e;
    border-radius: 4px;
    margin-top: 8px;
    font-size: 11px;
    padding: 8px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: #e94560;
    font-size: 10px;
    letter-spacing: 1px;
}
"""
RADIO_STYLE = """
QRadioButton {
    color: #c8c8d0;
    font-size: 12px;
    spacing: 6px;
}
QRadioButton::indicator {
    width: 14px;
    height: 14px;
    border-radius: 7px;
    border: 2px solid #556;
    background: #1a1a2e;
}
QRadioButton::indicator:hover {
    border-color: #e94560;
}
QRadioButton::indicator:checked {
    border: 2px solid #e94560;
    background: #e94560;
}
"""

CHECKBOX_STYLE = """
QCheckBox {
    color: #c8c8d0;
    font-size: 12px;
    spacing: 6px;
}
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 3px;
    border: 2px solid #556;
    background: #1a1a2e;
}
QCheckBox::indicator:hover {
    border-color: #e94560;
}
QCheckBox::indicator:checked {
    border: 2px solid #e94560;
    background: #e94560;
    image: none;
}
"""
COMBO_STYLE = """
QComboBox {
    background: #1a1a2e;
    color: #c8c8d0;
    border: 1px solid #2a3a5e;
    border-radius: 3px;
    padding: 4px 8px;
    font-size: 12px;
}
QComboBox::drop-down { border: none; }
QComboBox QAbstractItemView {
    background: #1a1a2e;
    color: #c8c8d0;
    selection-background-color: #e94560;
}
"""
SLIDER_STYLE = """
QSlider::groove:horizontal {
    height: 6px;
    background: #2a3a5e;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #e94560;
    width: 18px;
    height: 18px;
    margin: -6px 0;
    border-radius: 9px;
}
QSlider::sub-page:horizontal {
    background: #e94560;
    border-radius: 3px;
}
"""
BUTTON_STYLE = """
QPushButton {
    background: #e94560;
    color: white;
    border: none;
    border-radius: 4px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: bold;
}
QPushButton:hover { background: #ff5577; }
QPushButton:pressed { background: #c73350; }
QPushButton#secondary {
    background: #2a3a5e;
    color: #c8c8d0;
}
QPushButton#secondary:hover { background: #3a4a7e; }
"""
TEXTEDIT_STYLE = """
QPlainTextEdit {
    background: #1a1a2e;
    color: #c8c8d0;
    border: 1px solid #2a3a5e;
    border-radius: 3px;
    font-size: 12px;
    padding: 4px;
}
"""


def _section_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet("color: #e94560; font-size: 10px; letter-spacing: 1px; margin-top: 10px;")
    lbl.setFont(QFont("Consolas", 9))
    return lbl


class TaggerPanel(QWidget):
    tag_saved = pyqtSignal(str, str)   # (case_id, new_status)
    export_requested = pyqtSignal()

    def __init__(self, tag_store: TagStore, parent=None):
        super().__init__(parent)
        self._store = tag_store
        self._current_case_id: Optional[str] = None
        self._loading = False  # block signals during programmatic load

        self.setStyleSheet("background-color: #16213e;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header
        hdr = QLabel("TAGGER")
        hdr.setStyleSheet("color: #e94560; font-size: 11px; letter-spacing: 2px; "
                          "padding: 10px 12px 4px; background: #16213e;")
        hdr.setFont(QFont("Consolas", 10, QFont.Weight.Bold))
        outer.addWidget(hdr)

        # Scroll area for form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: #16213e; }")
        outer.addWidget(scroll, stretch=1)

        form_widget = QWidget()
        form_widget.setStyleSheet("background: #16213e;")
        self._form = QVBoxLayout(form_widget)
        self._form.setContentsMargins(12, 4, 12, 12)
        self._form.setSpacing(2)
        scroll.setWidget(form_widget)

        self._build_form()

        # Bottom buttons
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(12, 8, 12, 12)
        self._save_btn = QPushButton("Save Tag")
        self._save_btn.setStyleSheet(BUTTON_STYLE)
        self._save_btn.clicked.connect(self._on_save)
        self._export_btn = QPushButton("Export All Tags")
        self._export_btn.setObjectName("secondary")
        self._export_btn.setStyleSheet(BUTTON_STYLE)
        self._export_btn.clicked.connect(self.export_requested)
        btn_row.addWidget(self._save_btn)
        btn_row.addWidget(self._export_btn)
        outer.addLayout(btn_row)

        self._set_form_enabled(False)

    # ------------------------------------------------------------------
    # Form construction
    # ------------------------------------------------------------------

    def _build_form(self) -> None:
        f = self._form

        # Case ID display
        self._case_label = QLabel("No case selected")
        self._case_label.setStyleSheet("color: #c8c8d0; font-size: 13px; padding: 4px 0;")
        self._case_label.setFont(QFont("Consolas", 11, QFont.Weight.Bold))
        f.addWidget(self._case_label)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #2a3a5e;")
        f.addWidget(sep)

        # --- Scan Quality ---
        f.addWidget(_section_label("SCAN QUALITY"))
        self._quality_group = QButtonGroup(self)
        quality_widget = QWidget()
        quality_layout = QHBoxLayout(quality_widget)
        quality_layout.setContentsMargins(0, 0, 0, 0)
        quality_layout.setSpacing(8)
        for label in ("Excellent", "Acceptable", "Poor", "Unusable"):
            rb = QRadioButton(label)
            rb.setStyleSheet(RADIO_STYLE)
            self._quality_group.addButton(rb)
            quality_layout.addWidget(rb)
        quality_layout.addStretch()
        f.addWidget(quality_widget)

        # --- Tumor Presence ---
        f.addWidget(_section_label("TUMOR PRESENCE"))
        self._tumor_cb = QCheckBox("Tumor visible in PET")
        self._tumor_cb.setStyleSheet(CHECKBOX_STYLE)
        self._tumor_cb.toggled.connect(self._on_tumor_toggled)
        f.addWidget(self._tumor_cb)

        self._tumor_details = QWidget()
        td_layout = QVBoxLayout(self._tumor_details)
        td_layout.setContentsMargins(16, 2, 0, 2)
        td_layout.setSpacing(4)

        lbl_loc = QLabel("Primary location:")
        lbl_loc.setStyleSheet(LABEL_STYLE)
        td_layout.addWidget(lbl_loc)
        self._location_combo = QComboBox()
        self._location_combo.addItems([
            "Lung Upper Lobe", "Lung Lower Lobe", "Mediastinum", "Hilar", "Other"
        ])
        self._location_combo.setStyleSheet(COMBO_STYLE)
        td_layout.addWidget(self._location_combo)

        lbl_up = QLabel("Uptake pattern:")
        lbl_up.setStyleSheet(LABEL_STYLE)
        td_layout.addWidget(lbl_up)
        self._uptake_combo = QComboBox()
        self._uptake_combo.addItems(["Focal", "Diffuse", "Multifocal"])
        self._uptake_combo.setStyleSheet(COMBO_STYLE)
        td_layout.addWidget(self._uptake_combo)

        suv_row = QHBoxLayout()
        lbl_suv = QLabel("SUV max estimate:")
        lbl_suv.setStyleSheet(LABEL_STYLE)
        suv_row.addWidget(lbl_suv)
        self._suv_val_label = QLabel("0")
        self._suv_val_label.setStyleSheet("color: #e94560; font-size: 12px; font-weight: bold;")
        suv_row.addWidget(self._suv_val_label)
        suv_row.addStretch()
        td_layout.addLayout(suv_row)

        self._suv_slider = QSlider(Qt.Orientation.Horizontal)
        self._suv_slider.setRange(0, 30)
        self._suv_slider.setValue(0)
        self._suv_slider.setStyleSheet(SLIDER_STYLE)
        self._suv_slider.valueChanged.connect(
            lambda v: self._suv_val_label.setText(str(v))
        )
        td_layout.addWidget(self._suv_slider)

        self._tumor_details.setVisible(False)
        f.addWidget(self._tumor_details)

        # --- Histology ---
        f.addWidget(_section_label("HISTOLOGY LABEL"))
        self._histology_combo = QComboBox()
        self._histology_combo.addItems(HISTOLOGY_LABELS)
        self._histology_combo.setStyleSheet(COMBO_STYLE)
        f.addWidget(self._histology_combo)
        self._histology_source_label = QLabel("")
        self._histology_source_label.setStyleSheet("color: #666; font-size: 10px;")
        f.addWidget(self._histology_source_label)

        # --- Reviewer Notes ---
        f.addWidget(_section_label("REVIEWER NOTES"))
        self._notes_edit = QPlainTextEdit()
        self._notes_edit.setMaximumBlockCount(20)
        self._notes_edit.setPlaceholderText("Free-form observations (max 500 chars)...")
        self._notes_edit.setStyleSheet(TEXTEDIT_STYLE)
        self._notes_edit.setFixedHeight(90)
        self._notes_edit.textChanged.connect(self._limit_notes)
        f.addWidget(self._notes_edit)
        self._notes_char_label = QLabel("0 / 500")
        self._notes_char_label.setStyleSheet("color: #666; font-size: 10px; text-align: right;")
        self._notes_char_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        f.addWidget(self._notes_char_label)

        # --- Confidence ---
        f.addWidget(_section_label("CONFIDENCE SCORE"))
        conf_row = QHBoxLayout()
        conf_row.setSpacing(8)
        lbl_uncertain = QLabel("1 Uncertain")
        lbl_uncertain.setStyleSheet("color: #666; font-size: 10px;")
        conf_row.addWidget(lbl_uncertain)
        self._confidence_slider = QSlider(Qt.Orientation.Horizontal)
        self._confidence_slider.setRange(1, 5)
        self._confidence_slider.setValue(3)
        self._confidence_slider.setTickInterval(1)
        self._confidence_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self._confidence_slider.setStyleSheet(SLIDER_STYLE)
        conf_row.addWidget(self._confidence_slider, stretch=1)
        lbl_confident = QLabel("5 Confident")
        lbl_confident.setStyleSheet("color: #666; font-size: 10px;")
        conf_row.addWidget(lbl_confident)
        self._conf_val_label = QLabel("3")
        self._conf_val_label.setStyleSheet("color: #e94560; font-size: 12px; font-weight: bold; min-width: 16px;")
        conf_row.addWidget(self._conf_val_label)
        self._confidence_slider.valueChanged.connect(
            lambda v: self._conf_val_label.setText(str(v))
        )
        f.addLayout(conf_row)

        f.addStretch()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_case(self, case_id: str) -> None:
        """Populate form with stored tag for case_id."""
        self._current_case_id = case_id
        self._loading = True
        case = self._store.get_case(case_id)
        if case is None:
            self._set_form_enabled(False)
            self._loading = False
            return

        tag = case["tag"]
        self._case_label.setText(case_id)
        self._set_form_enabled(True)

        # Scan quality
        for btn in self._quality_group.buttons():
            if btn.text() == tag.get("scan_quality"):
                btn.setChecked(True)
                break
            else:
                btn.setAutoExclusive(False)
                btn.setChecked(False)
                btn.setAutoExclusive(True)

        # Tumor
        self._tumor_cb.setChecked(bool(tag.get("tumor_present", False)))
        loc = tag.get("tumor_location") or "Lung Upper Lobe"
        idx = self._location_combo.findText(loc)
        self._location_combo.setCurrentIndex(max(0, idx))
        up = tag.get("uptake_pattern") or "Focal"
        idx = self._uptake_combo.findText(up)
        self._uptake_combo.setCurrentIndex(max(0, idx))
        self._suv_slider.setValue(int(tag.get("suv_max_estimate") or 0))

        # Histology
        hl = tag.get("histology_label") or "Unknown"
        idx = self._histology_combo.findText(hl)
        self._histology_combo.setCurrentIndex(max(0, idx))
        src = tag.get("histology_source", "unknown")
        self._histology_source_label.setText(
            "auto-detected from filename" if src == "auto_filename" else "manually set"
        )

        # Notes
        notes = tag.get("reviewer_notes") or ""
        self._notes_edit.setPlainText(notes)

        # Confidence
        self._confidence_slider.setValue(int(tag.get("confidence_score") or 3))

        self._loading = False

    def _on_tumor_toggled(self, checked: bool) -> None:
        self._tumor_details.setVisible(checked)

    def _limit_notes(self) -> None:
        text = self._notes_edit.toPlainText()
        if len(text) > 500:
            cursor = self._notes_edit.textCursor()
            self._notes_edit.setPlainText(text[:500])
            self._notes_edit.setTextCursor(cursor)
        self._notes_char_label.setText(f"{min(len(text), 500)} / 500")

    def _collect_tag(self) -> dict:
        quality_btn = self._quality_group.checkedButton()
        quality = quality_btn.text() if quality_btn else None
        tumor = self._tumor_cb.isChecked()
        updates = {
            "scan_quality": quality,
            "tumor_present": tumor,
            "tumor_location": self._location_combo.currentText() if tumor else None,
            "uptake_pattern": self._uptake_combo.currentText() if tumor else None,
            "suv_max_estimate": self._suv_slider.value() if tumor else None,
            "histology_label": self._histology_combo.currentText(),
            "histology_source": self._get_histology_source(),
            "reviewer_notes": self._notes_edit.toPlainText(),
            "confidence_score": self._confidence_slider.value(),
        }
        return updates

    def _get_histology_source(self) -> str:
        src = self._histology_source_label.text()
        if "auto" in src:
            return "auto_filename"
        return "manual"

    def _on_save(self) -> None:
        if self._current_case_id is None:
            return
        updates = self._collect_tag()
        self._store.save_tag(self._current_case_id, updates)
        case = self._store.get_case(self._current_case_id)
        status = case["tag_status"] if case else "untagged"
        self.tag_saved.emit(self._current_case_id, status)

    def _set_form_enabled(self, enabled: bool) -> None:
        for widget in (
            self._tumor_cb, self._histology_combo,
            self._notes_edit, self._confidence_slider,
            self._suv_slider, self._location_combo, self._uptake_combo,
            self._save_btn,
        ):
            widget.setEnabled(enabled)
        for btn in self._quality_group.buttons():
            btn.setEnabled(enabled)
        if not enabled:
            self._case_label.setText("No case selected")
