"""VTK QWidget integration for 3D volume rendering and 2D slice viewing."""

from __future__ import annotations

from typing import Optional

import vtk
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QSizePolicy
from vtkmodules.qt.QVTKRenderWindowInteractor import QVTKRenderWindowInteractor

from core.volume_builder import (
    numpy_to_vtk_image,
    build_pet_volume,
    build_ct_volume,
    update_pet_opacity,
)
from core.dicom_loader import SeriesInfo
from PyQt6.QtCore import pyqtSignal


class VtkWidget(QWidget):
    """Wraps QVTKRenderWindowInteractor; handles 3D volume and 2D slice modes."""

    slice_changed = pyqtSignal(int, int)  # (current_index, total_slices)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._vtk_widget = QVTKRenderWindowInteractor(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._vtk_widget)

        self._rw = self._vtk_widget.GetRenderWindow()
        self._interactor = self._rw.GetInteractor()

        # Our permanent 3D renderer — we own this and swap it in/out
        self._ren = vtk.vtkRenderer()
        self._ren.SetBackground(0.04, 0.04, 0.08)
        self._rw.AddRenderer(self._ren)

        self._style_3d = vtk.vtkInteractorStyleTrackballCamera()
        self._interactor.SetInteractorStyle(self._style_3d)
        self._interactor.AddObserver("KeyPressEvent", self._on_key_press)

        # Volume state
        self._pet_image: Optional[vtk.vtkImageData] = None
        self._ct_image: Optional[vtk.vtkImageData] = None
        self._pet_volume: Optional[vtk.vtkVolume] = None
        self._ct_volume: Optional[vtk.vtkVolume] = None
        self._show_pet = True

        # 2D slice mode state
        self._mode_2d = False
        self._image_viewer: Optional[vtk.vtkImageViewer2] = None
        self._slice_orientation = "axial"
        self._current_slice = 0
        # Observer tags so we can remove them when leaving 2D mode
        self._wheel_fwd_tag: Optional[int] = None
        self._wheel_bwd_tag: Optional[int] = None

        self._vtk_widget.Initialize()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_series(self, pet: Optional[SeriesInfo], ct: Optional[SeriesInfo]) -> None:
        """Load PET and/or CT series into the viewer."""
        # Always land in 3D mode on a new case load
        self._teardown_image_viewer()

        self._pet_image = None
        self._ct_image = None
        self._pet_volume = None
        self._ct_volume = None

        if pet is not None and pet.pixel_array is not None:
            self._pet_image = numpy_to_vtk_image(pet.pixel_array, pet.spacing)
            self._pet_volume = build_pet_volume(self._pet_image, threshold=0.2)

        if ct is not None and ct.pixel_array is not None:
            self._ct_image = numpy_to_vtk_image(ct.pixel_array, ct.spacing)
            self._ct_volume = build_ct_volume(self._ct_image)

        self._mode_2d = False
        self._show_pet = True
        self._refresh_3d()

    def set_threshold(self, value: float) -> None:
        """Update PET opacity threshold (0.0–1.0)."""
        if self._pet_volume is not None and self._pet_image is not None:
            update_pet_opacity(self._pet_volume, self._pet_image, value)
            self._rw.Render()

    def set_2d_mode(self, orientation: str) -> None:
        """Switch to 2D slice view: 'axial', 'coronal', 'sagittal'."""
        self._mode_2d = True
        self._slice_orientation = orientation
        self._setup_image_viewer()

    def set_3d_mode(self) -> None:
        """Switch back to 3D volume rendering."""
        self._mode_2d = False
        self._teardown_image_viewer()
        self._refresh_3d()

    def toggle_pet_ct(self) -> None:
        """Toggle between PET and CT volumes in 3D mode."""
        if self._mode_2d:
            return
        self._show_pet = not self._show_pet
        self._refresh_3d()

    def reset_camera(self) -> None:
        self._ren.ResetCamera()
        self._rw.Render()

    def scroll_slice(self, delta: int) -> None:
        if not self._mode_2d or self._image_viewer is None:
            return
        mn = self._image_viewer.GetSliceMin()
        mx = self._image_viewer.GetSliceMax()
        new_slice = max(mn, min(mx, self._current_slice + delta))
        self._current_slice = new_slice
        self._image_viewer.SetSlice(new_slice)
        self._image_viewer.Render()
        self.slice_changed.emit(new_slice - mn, mx - mn + 1)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _refresh_3d(self) -> None:
        """Rebuild 3D scene in self._ren and render."""
        self._ren.RemoveAllViewProps()

        if self._show_pet and self._pet_volume is not None:
            self._ren.AddVolume(self._pet_volume)
        elif not self._show_pet and self._ct_volume is not None:
            self._ren.AddVolume(self._ct_volume)
        elif self._pet_volume is not None:
            self._ren.AddVolume(self._pet_volume)
        elif self._ct_volume is not None:
            self._ren.AddVolume(self._ct_volume)

        self._interactor.SetInteractorStyle(self._style_3d)
        self._ren.ResetCamera()
        self._rw.Render()

    def _setup_image_viewer(self) -> None:
        """Enter 2D mode: remove our 3D renderer, install vtkImageViewer2's renderer."""
        image = self._pet_image if self._show_pet else self._ct_image
        if image is None:
            image = self._pet_image or self._ct_image
        if image is None:
            return

        # Clean up any previous 2D viewer first
        self._teardown_image_viewer()

        # Remove our 3D renderer so the image viewer gets a clean window
        self._rw.RemoveRenderer(self._ren)

        self._image_viewer = vtk.vtkImageViewer2()
        self._image_viewer.SetRenderWindow(self._rw)
        self._image_viewer.SetupInteractor(self._interactor)
        self._image_viewer.SetInputData(image)

        orientation_map = {
            "axial":    vtk.vtkImageViewer2.SLICE_ORIENTATION_XY,
            "coronal":  vtk.vtkImageViewer2.SLICE_ORIENTATION_XZ,
            "sagittal": vtk.vtkImageViewer2.SLICE_ORIENTATION_YZ,
        }
        self._image_viewer.SetSliceOrientation(
            orientation_map.get(self._slice_orientation,
                                vtk.vtkImageViewer2.SLICE_ORIENTATION_XY)
        )

        mid = (self._image_viewer.GetSliceMin() + self._image_viewer.GetSliceMax()) // 2
        self._current_slice = mid
        self._image_viewer.SetSlice(mid)

        style = vtk.vtkInteractorStyleImage()
        self._interactor.SetInteractorStyle(style)

        # Add wheel observers and remember their tags so we can remove them later
        self._wheel_fwd_tag = self._interactor.AddObserver(
            "MouseWheelForwardEvent", lambda o, e: self.scroll_slice(1)
        )
        self._wheel_bwd_tag = self._interactor.AddObserver(
            "MouseWheelBackwardEvent", lambda o, e: self.scroll_slice(-1)
        )

        self._image_viewer.GetRenderer().SetBackground(0.04, 0.04, 0.08)
        self._image_viewer.Render()
        mn = self._image_viewer.GetSliceMin()
        mx = self._image_viewer.GetSliceMax()
        self.slice_changed.emit(mid - mn, mx - mn + 1)

    def _teardown_image_viewer(self) -> None:
        """Leave 2D mode: remove the image viewer's renderer, restore our 3D renderer."""
        if self._image_viewer is not None:
            # Remove wheel observers by tag
            if self._wheel_fwd_tag is not None:
                self._interactor.RemoveObserver(self._wheel_fwd_tag)
                self._wheel_fwd_tag = None
            if self._wheel_bwd_tag is not None:
                self._interactor.RemoveObserver(self._wheel_bwd_tag)
                self._wheel_bwd_tag = None

            # Remove the renderer the image viewer installed
            viewer_ren = self._image_viewer.GetRenderer()
            if viewer_ren is not None:
                self._rw.RemoveRenderer(viewer_ren)

            self._image_viewer = None

        # Always make sure our 3D renderer is back in the window
        # (AddRenderer is a no-op if it's already present)
        self._rw.AddRenderer(self._ren)

    def _on_key_press(self, obj, event) -> None:
        key = self._interactor.GetKeySym()
        if key in ("r", "R"):
            self.reset_camera()
        elif key in ("i", "I"):
            self.toggle_pet_ct()

    def get_render_window(self):
        return self._rw
