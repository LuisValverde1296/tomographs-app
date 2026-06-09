"""QMainWindow layout: left 3D viewer + controls, right tagger panel."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Optional

from PyQt6.QtCore import Qt, QThread, pyqtSignal, QObject
from PyQt6.QtGui import QFont, QAction
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QSplitter, QLabel, QSlider, QPushButton, QButtonGroup,
    QFrame, QFileDialog, QMessageBox, QProgressDialog,
    QStatusBar,
)

from core.dicom_loader import load_dicom_folder, LoadResult
from core.tag_store import TagStore, SESSION_FILENAME
from core.auto_label import infer_histology

from ui.vtk_widget import VtkWidget
from ui.case_list import CaseListWidget
from ui.tagger_panel import TaggerPanel


DARK_STYLE = """
QMainWindow, QWidget {
    background-color: #1a1a2e;
    color: #c8c8d0;
}
QMenuBar {
    background: #16213e;
    color: #c8c8d0;
    border-bottom: 1px solid #2a3a5e;
}
QMenuBar::item:selected { background: #e94560; }
QMenu {
    background: #16213e;
    color: #c8c8d0;
    border: 1px solid #2a3a5e;
}
QMenu::item:selected { background: #e94560; }
QStatusBar {
    background: #16213e;
    color: #888;
    font-size: 11px;
    border-top: 1px solid #2a3a5e;
}
QSplitter::handle { background: #2a3a5e; width: 2px; }
QToolButton { background: transparent; color: #c8c8d0; }
"""

METADATA_STYLE = "color: #c8c8d0; font-family: Consolas, monospace; font-size: 11px; padding: 4px;"

SLIDER_STYLE = """
QSlider::groove:horizontal {
    height: 6px; background: #2a3a5e; border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #e94560; width: 18px; height: 18px;
    margin: -6px 0; border-radius: 9px;
}
QSlider::sub-page:horizontal { background: #e94560; border-radius: 3px; }
"""

MODE_BTN_STYLE = """
QPushButton {
    background: #2a3a5e; color: #c8c8d0;
    border: none; border-radius: 3px;
    padding: 5px 10px; font-size: 11px;
}
QPushButton:checked { background: #e94560; color: white; }
QPushButton:hover { background: #3a4a7e; }
"""


class LoadWorker(QObject):
    finished = pyqtSignal(object)  # LoadResult
    error = pyqtSignal(str)

    def __init__(self, folder: str):
        super().__init__()
        self._folder = folder

    def run(self):
        try:
            result = load_dicom_folder(self._folder)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PET Tagger — Lung-PET-CT-Dx")
        self.resize(1400, 850)
        self.setStyleSheet(DARK_STYLE)

        self._tag_store = TagStore()
        self._current_case_id: Optional[str] = None
        self._load_results: dict[str, LoadResult] = {}
        self._dataset_folder: Optional[str] = None
        self._last_save: Optional[str] = None
        self._active_threads: list = []  # keep refs to prevent GC

        self._build_menu()
        self._build_central()
        self._build_status_bar()

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _build_menu(self) -> None:
        mb = self.menuBar()

        file_menu = mb.addMenu("File")
        act_open = QAction("Open Dataset Folder…", self)
        act_open.setShortcut("Ctrl+O")
        act_open.triggered.connect(self._open_dataset)
        file_menu.addAction(act_open)

        act_export = QAction("Export Tags…", self)
        act_export.setShortcut("Ctrl+E")
        act_export.triggered.connect(self._export_tags)
        file_menu.addAction(act_export)

        file_menu.addSeparator()
        act_exit = QAction("Exit", self)
        act_exit.setShortcut("Ctrl+Q")
        act_exit.triggered.connect(self.close)
        file_menu.addAction(act_exit)

        view_menu = mb.addMenu("View")
        act_3d = QAction("Toggle 3D / 2D Mode", self)
        act_3d.triggered.connect(self._toggle_view_mode)
        view_menu.addAction(act_3d)
        act_reset = QAction("Reset Camera", self)
        act_reset.setShortcut("R")
        act_reset.triggered.connect(self._reset_camera)
        view_menu.addAction(act_reset)

        help_menu = mb.addMenu("Help")
        act_about = QAction("About / Dataset Citation", self)
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)

    def _build_central(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setHandleWidth(2)
        main_layout.addWidget(splitter)

        # LEFT: viewer + controls
        left_widget = QWidget()
        left_widget.setStyleSheet("background: #0d0d1a;")
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        # VTK viewer (fills left panel)
        self._vtk = VtkWidget()
        self._vtk.slice_changed.connect(self._on_slice_changed)
        left_layout.addWidget(self._vtk, stretch=1)

        # Controls bar below viewer
        ctrl_bar = QWidget()
        ctrl_bar.setStyleSheet("background: #16213e; border-top: 1px solid #2a3a5e;")
        ctrl_bar.setFixedHeight(110)
        ctrl_layout = QVBoxLayout(ctrl_bar)
        ctrl_layout.setContentsMargins(10, 6, 10, 6)
        ctrl_layout.setSpacing(4)

        # Threshold slider
        thr_row = QHBoxLayout()
        thr_lbl = QLabel("Intensity threshold:")
        thr_lbl.setStyleSheet("color: #9ca3af; font-size: 11px;")
        thr_row.addWidget(thr_lbl)
        self._threshold_slider = QSlider(Qt.Orientation.Horizontal)
        self._threshold_slider.setRange(0, 100)
        self._threshold_slider.setValue(20)
        self._threshold_slider.setStyleSheet(SLIDER_STYLE)
        self._threshold_slider.valueChanged.connect(self._on_threshold_changed)
        thr_row.addWidget(self._threshold_slider, stretch=1)
        self._thr_val_lbl = QLabel("20%")
        self._thr_val_lbl.setStyleSheet("color: #e94560; font-size: 11px; min-width: 32px;")
        thr_row.addWidget(self._thr_val_lbl)
        ctrl_layout.addLayout(thr_row)

        # View mode buttons
        mode_row = QHBoxLayout()
        mode_row.setSpacing(4)
        self._mode_btn_group = QButtonGroup(self)
        self._mode_btn_group.setExclusive(True)
        for label, mode in (("3D", "3d"), ("Axial", "axial"), ("Coronal", "coronal"), ("Sagittal", "sagittal")):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet(MODE_BTN_STYLE)
            btn.setProperty("mode", mode)
            if mode == "3d":
                btn.setChecked(True)
            self._mode_btn_group.addButton(btn)
            mode_row.addWidget(btn)
        mode_row.addStretch()
        self._mode_btn_group.buttonClicked.connect(self._on_mode_button_clicked)
        ctrl_layout.addLayout(mode_row)

        # Metadata panel
        self._meta_label = QLabel("No data loaded")
        self._meta_label.setStyleSheet(METADATA_STYLE)
        self._meta_label.setFont(QFont("Consolas", 10))
        self._meta_label.setWordWrap(True)
        ctrl_layout.addWidget(self._meta_label)

        left_layout.addWidget(ctrl_bar)
        splitter.addWidget(left_widget)

        # RIGHT: case list + tagger
        right_widget = QWidget()
        right_widget.setStyleSheet("background: #16213e;")
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._case_list = CaseListWidget()
        self._case_list.setFixedHeight(220)
        self._case_list.case_selected.connect(self._on_case_selected)
        right_layout.addWidget(self._case_list)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #2a3a5e; margin: 0;")
        right_layout.addWidget(sep)

        self._tagger = TaggerPanel(self._tag_store)
        self._tagger.tag_saved.connect(self._on_tag_saved)
        self._tagger.export_requested.connect(self._export_tags)
        right_layout.addWidget(self._tagger, stretch=1)

        splitter.addWidget(right_widget)
        splitter.setSizes([900, 500])

    def _build_status_bar(self) -> None:
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._status_case_lbl = QLabel("No case loaded")
        self._status_progress_lbl = QLabel("")
        self._status_save_lbl = QLabel("")
        for lbl in (self._status_case_lbl, self._status_progress_lbl, self._status_save_lbl):
            lbl.setStyleSheet("color: #888; font-size: 11px; padding: 0 8px;")
        self._status_bar.addWidget(self._status_case_lbl)
        self._status_bar.addWidget(self._status_progress_lbl)
        self._status_bar.addPermanentWidget(self._status_save_lbl)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _open_dataset(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Open Dataset Folder", "",
                                                   QFileDialog.Option.ShowDirsOnly)
        if not folder:
            return
        self._dataset_folder = folder
        self._tag_store.set_session_path(folder)
        self._load_dataset_folder(folder)

    def _load_dataset_folder(self, folder: str) -> None:
        """
        Scan the dataset folder for patient cases.

        Supports two layouts:
          - Flat:    <dataset>/<patient>/*.dcm
          - Nested:  <dataset>/<patient>/<study>/<series>/*.dcm  (TCIA NBIA layout)

        Each immediate sub-folder of <dataset> becomes one case; the loader
        will recursively find all DICOMs inside it.
        """
        sub_folders = []
        for entry in sorted(os.listdir(folder)):
            full = os.path.join(folder, entry)
            if os.path.isdir(full):
                sub_folders.append((entry, full))

        if not sub_folders:
            # dataset folder IS the single patient folder
            sub_folders = [(os.path.basename(folder), folder)]

        progress = QProgressDialog(
            "Scanning patient folders…", "Cancel", 0, len(sub_folders), self
        )
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(300)
        progress.setStyleSheet("background: #1a1a2e; color: #c8c8d0;")

        for i, (case_name, case_folder) in enumerate(sub_folders):
            if progress.wasCanceled():
                break
            progress.setValue(i)
            progress.setLabelText(f"Registering {case_name}…")
            self._register_case(case_name, case_folder)

        progress.setValue(len(sub_folders))

        # Restore any previously saved tags for this dataset
        loaded = self._tag_store.load_session()
        self._case_list.populate(self._tag_store.all_cases())
        self._update_status_bar()

        if loaded:
            self._status_save_lbl.setText(f"Session restored from {SESSION_FILENAME}")

    def _register_case(self, case_name: str, folder: str) -> None:
        hist_label, hist_src = infer_histology(case_name)
        self._tag_store.add_case(
            case_id=case_name,
            dicom_folder=folder,
            dicom_metadata={},  # filled on load
            histology_label=hist_label,
            histology_source=hist_src,
        )

    def _on_case_selected(self, case_id: str) -> None:
        self._current_case_id = case_id
        self._status_case_lbl.setText(f"Case: {case_id}")
        self._tagger.load_case(case_id)

        case = self._tag_store.get_case(case_id)
        if case is None:
            return

        folder = case["dicom_folder"]
        if case_id not in self._load_results:
            self._load_series(case_id, folder)
        else:
            self._display_series(case_id)

    def _load_series(self, case_id: str, folder: str) -> None:
        thread = QThread(self)
        worker = LoadWorker(folder)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        self._active_threads.append((thread, worker))  # prevent GC

        def on_finished(result: LoadResult):
            self._load_results[case_id] = result
            if result.warnings:
                self._status_save_lbl.setText(f"⚠ {result.warnings[0]}")
            self._update_case_metadata(case_id, result)
            self._display_series(case_id)
            thread.quit()
            self._active_threads[:] = [(t, w) for t, w in self._active_threads if t is not thread]

        def on_error(msg: str):
            QMessageBox.warning(self, "DICOM Load Error", msg)
            thread.quit()
            self._active_threads[:] = [(t, w) for t, w in self._active_threads if t is not thread]

        worker.finished.connect(on_finished)
        worker.error.connect(on_error)
        thread.start()

    def _update_case_metadata(self, case_id: str, result: LoadResult) -> None:
        case = self._tag_store.get_case(case_id)
        if case is None:
            return
        # Pick PET series for primary metadata, fallback to first
        series = result.series.get("PT") or result.series.get("CT") or (
            next(iter(result.series.values())) if result.series else None
        )
        if series is None:
            return
        meta = {
            "patient_id": series.patient_id,
            "study_date": series.study_date,
            "modality": series.modality,
            "slice_count": len(series.files),
            "voxel_spacing_mm": list(series.spacing),
            "manufacturer": series.manufacturer,
            "scanner_model": series.scanner_model,
        }
        case["dicom_metadata"] = meta

    def _display_series(self, case_id: str) -> None:
        result = self._load_results.get(case_id)
        if result is None:
            return
        pet = result.series.get("PT")
        ct = result.series.get("CT")
        self._vtk.load_series(pet, ct)

        # Reset view mode buttons to 3D to match the viewer state
        for btn in self._mode_btn_group.buttons():
            btn.setChecked(btn.property("mode") == "3d")

        # Update metadata label
        series = pet or ct
        if series:
            spacing_str = " × ".join(f"{s:.2f}" for s in series.spacing)
            self._meta_label.setText(
                f"Patient: {series.patient_id or '—'}  |  "
                f"Date: {series.study_date or '—'}  |  "
                f"Modality: {series.modality}  |  "
                f"Slices: {len(series.files)}  |  "
                f"Spacing: {spacing_str} mm"
            )

    def _on_threshold_changed(self, value: int) -> None:
        self._thr_val_lbl.setText(f"{value}%")
        self._vtk.set_threshold(value / 100.0)

    def _on_mode_button_clicked(self, btn) -> None:
        # Ensure clicked button stays checked (QButtonGroup exclusive can uncheck on re-click)
        if not btn.isChecked():
            btn.setChecked(True)
        self._on_mode_button(btn)

    def _on_mode_button(self, btn) -> None:
        mode = btn.property("mode")
        if mode == "3d":
            self._vtk.set_3d_mode()
        else:
            self._vtk.set_2d_mode(mode)

    def _toggle_view_mode(self) -> None:
        btns = self._mode_btn_group.buttons()
        for i, btn in enumerate(btns):
            if btn.isChecked():
                next_btn = btns[(i + 1) % len(btns)]
                next_btn.setChecked(True)
                self._on_mode_button(next_btn)
                break

    def _reset_camera(self) -> None:
        self._vtk.reset_camera()

    def _on_slice_changed(self, current: int, total: int) -> None:
        self._status_case_lbl.setText(
            f"Case: {self._current_case_id or '—'}  |  Slice {current + 1} / {total}"
        )

    def _on_tag_saved(self, case_id: str, status: str) -> None:
        self._case_list.update_status(case_id, status)
        self._update_status_bar()
        saved_path = self._tag_store.save_session()
        if saved_path:
            ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
            self._status_save_lbl.setText(f"Saved {ts}")

    def _export_tags(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Tags", "pet_tags_export.json", "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            self._tag_store.export_to_file(path)
            QMessageBox.information(self, "Export Complete", f"Tags exported to:\n{path}")
        except Exception as e:
            QMessageBox.critical(self, "Export Error", str(e))

    def _update_status_bar(self) -> None:
        tagged = self._tag_store.tagged_count()
        total = self._tag_store.total_count()
        self._status_progress_lbl.setText(f"{tagged} / {total} tagged")

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "About PET Tagger",
            "<b>PET Tagger v1.0</b><br><br>"
            "<b>Dataset:</b> Lung-PET-CT-Dx<br>"
            "<b>Source:</b> The Cancer Imaging Archive (TCIA)<br><br>"
            "<b>Citation:</b><br>"
            "Yilmaz E, Ficarra V, et al. Lung-PET-CT-Dx. "
            "The Cancer Imaging Archive. 2021.<br>"
            "https://doi.org/10.7937/TCIA.2020.NNC2-0461<br><br>"
            "<b>License:</b> Creative Commons Attribution 4.0 (CC BY 4.0)<br><br>"
            "Built with PyQt6, VTK, pydicom.",
        )
