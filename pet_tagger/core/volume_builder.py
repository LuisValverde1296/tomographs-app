"""Convert numpy pixel arrays to VTK image data and configure volume rendering."""

from __future__ import annotations

import numpy as np
import vtk
from vtk.util import numpy_support


def numpy_to_vtk_image(array: np.ndarray, spacing: tuple[float, float, float]) -> vtk.vtkImageData:
    """
    Convert (slices, rows, cols) float32 numpy array to vtkImageData.
    spacing: (z_mm, y_mm, x_mm)
    """
    arr = np.ascontiguousarray(array.astype(np.float32))
    slices, rows, cols = arr.shape

    image_data = vtk.vtkImageData()
    image_data.SetDimensions(cols, rows, slices)
    image_data.SetSpacing(spacing[2], spacing[1], spacing[0])
    image_data.SetOrigin(0.0, 0.0, 0.0)

    flat = arr.ravel(order="C")
    vtk_array = numpy_support.numpy_to_vtk(flat, deep=True, array_type=vtk.VTK_FLOAT)
    vtk_array.SetName("Intensity")
    image_data.GetPointData().SetScalars(vtk_array)
    return image_data


def build_pet_volume(
    image_data: vtk.vtkImageData,
    threshold: float = 0.2,
) -> vtk.vtkVolume:
    """
    Build a VTK volume with hot colormap transfer function for PET.
    threshold: fraction 0–1 controlling where opacity ramp begins.
    """
    scalar_range = image_data.GetScalarRange()
    lo, hi = scalar_range
    span = hi - lo if hi > lo else 1.0

    # Opacity transfer function — low uptake transparent, high uptake opaque
    otf = vtk.vtkPiecewiseFunction()
    t0 = lo + threshold * span
    t1 = lo + (threshold + 0.15) * span
    otf.AddPoint(lo, 0.0)
    otf.AddPoint(t0, 0.0)
    otf.AddPoint(t1, 0.15)
    otf.AddPoint(hi, 1.0)

    # Color transfer function: hot colormap (black→red→yellow→white)
    ctf = vtk.vtkColorTransferFunction()
    ctf.AddRGBPoint(lo,              0.0, 0.0, 0.0)   # black
    ctf.AddRGBPoint(lo + 0.25 * span, 0.5, 0.0, 0.0)  # dark red
    ctf.AddRGBPoint(lo + 0.50 * span, 1.0, 0.0, 0.0)  # red
    ctf.AddRGBPoint(lo + 0.70 * span, 1.0, 0.5, 0.0)  # orange
    ctf.AddRGBPoint(lo + 0.85 * span, 1.0, 1.0, 0.0)  # yellow
    ctf.AddRGBPoint(hi,              1.0, 1.0, 1.0)   # white

    vp = vtk.vtkVolumeProperty()
    vp.SetScalarOpacity(otf)
    vp.SetColor(ctf)
    vp.SetInterpolationTypeToLinear()
    vp.ShadeOff()

    mapper = vtk.vtkGPUVolumeRayCastMapper()
    mapper.SetInputData(image_data)
    mapper.SetBlendModeToComposite()
    mapper.AutoAdjustSampleDistancesOn()

    volume = vtk.vtkVolume()
    volume.SetMapper(mapper)
    volume.SetProperty(vp)
    return volume


def build_ct_volume(image_data: vtk.vtkImageData) -> vtk.vtkVolume:
    """Build a VTK volume with grayscale windowed transfer function for CT."""
    scalar_range = image_data.GetScalarRange()
    lo, hi = scalar_range
    span = hi - lo if hi > lo else 1.0

    # Typical soft-tissue window
    ww, wl = 400.0, 40.0  # HU window width/level
    w_lo = wl - ww / 2
    w_hi = wl + ww / 2

    otf = vtk.vtkPiecewiseFunction()
    otf.AddPoint(lo, 0.0)
    otf.AddPoint(max(lo, w_lo), 0.0)
    otf.AddPoint(min(hi, w_hi), 0.4)
    otf.AddPoint(hi, 0.4)

    ctf = vtk.vtkColorTransferFunction()
    ctf.AddRGBPoint(lo,  0.0, 0.0, 0.0)
    ctf.AddRGBPoint(max(lo, w_lo), 0.05, 0.05, 0.05)
    ctf.AddRGBPoint(min(hi, w_hi), 0.9,  0.9,  0.9)
    ctf.AddRGBPoint(hi,  1.0, 1.0, 1.0)

    vp = vtk.vtkVolumeProperty()
    vp.SetScalarOpacity(otf)
    vp.SetColor(ctf)
    vp.SetInterpolationTypeToLinear()
    vp.ShadeOn()
    vp.SetAmbient(0.3)
    vp.SetDiffuse(0.7)

    mapper = vtk.vtkGPUVolumeRayCastMapper()
    mapper.SetInputData(image_data)
    mapper.SetBlendModeToComposite()
    mapper.AutoAdjustSampleDistancesOn()

    volume = vtk.vtkVolume()
    volume.SetMapper(mapper)
    volume.SetProperty(vp)
    return volume


def update_pet_opacity(volume: vtk.vtkVolume, image_data: vtk.vtkImageData, threshold: float) -> None:
    """Update PET opacity transfer function in place (0.0–1.0 threshold)."""
    scalar_range = image_data.GetScalarRange()
    lo, hi = scalar_range
    span = hi - lo if hi > lo else 1.0

    t0 = lo + threshold * span
    t1 = lo + (threshold + 0.15) * span

    otf = volume.GetProperty().GetScalarOpacity()
    otf.RemoveAllPoints()
    otf.AddPoint(lo, 0.0)
    otf.AddPoint(t0, 0.0)
    otf.AddPoint(t1, 0.15)
    otf.AddPoint(hi, 1.0)
