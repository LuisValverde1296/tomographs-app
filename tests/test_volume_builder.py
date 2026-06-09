"""Tests for core/volume_builder.py — numpy→VTK conversion and transfer functions."""

import numpy as np
import pytest
import vtk

from core.volume_builder import (
    numpy_to_vtk_image,
    build_pet_volume,
    build_ct_volume,
    update_pet_opacity,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_array(slices=4, rows=8, cols=8, lo=0.0, hi=1000.0) -> np.ndarray:
    arr = np.linspace(lo, hi, slices * rows * cols, dtype=np.float32)
    return arr.reshape(slices, rows, cols)


# ---------------------------------------------------------------------------
# numpy_to_vtk_image
# ---------------------------------------------------------------------------

class TestNumpyToVtkImage:
    def test_dimensions_match(self):
        arr = make_array(4, 8, 16)
        img = numpy_to_vtk_image(arr, (5.0, 1.0, 1.0))
        cols, rows, slices = img.GetDimensions()
        assert (slices, rows, cols) == (4, 8, 16)

    def test_spacing_assigned(self):
        img = numpy_to_vtk_image(make_array(), (5.0, 1.5, 1.5))
        sx, sy, sz = img.GetSpacing()
        assert sz == pytest.approx(5.0)
        assert sy == pytest.approx(1.5)
        assert sx == pytest.approx(1.5)

    def test_scalar_range_matches_input(self):
        arr = make_array(lo=0.0, hi=500.0)
        img = numpy_to_vtk_image(arr, (1.0, 1.0, 1.0))
        lo, hi = img.GetScalarRange()
        assert lo == pytest.approx(0.0, abs=1.0)
        assert hi == pytest.approx(500.0, abs=1.0)

    def test_output_type_is_vtkImageData(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        assert isinstance(img, vtk.vtkImageData)

    def test_scalars_named_intensity(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        assert img.GetPointData().GetScalars().GetName() == "Intensity"

    def test_origin_is_zero(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        assert img.GetOrigin() == (0.0, 0.0, 0.0)

    def test_non_contiguous_array_handled(self):
        """Transposed arrays (non-contiguous) must not raise."""
        arr = np.zeros((8, 4, 4), dtype=np.float32).T  # non-contiguous
        img = numpy_to_vtk_image(arr, (1.0, 1.0, 1.0))
        assert img is not None

    def test_single_slice_array(self):
        arr = make_array(slices=1, rows=16, cols=16)
        img = numpy_to_vtk_image(arr, (1.0, 1.0, 1.0))
        _, _, slices = img.GetDimensions()
        assert slices == 1


# ---------------------------------------------------------------------------
# build_pet_volume
# ---------------------------------------------------------------------------

class TestBuildPetVolume:
    def test_returns_vtk_volume(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img)
        assert isinstance(vol, vtk.vtkVolume)

    def test_has_mapper(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img)
        assert vol.GetMapper() is not None

    def test_has_property(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img)
        assert vol.GetProperty() is not None

    def test_opacity_at_low_end_is_zero(self):
        img = numpy_to_vtk_image(make_array(lo=0.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img, threshold=0.2)
        otf = vol.GetProperty().GetScalarOpacity()
        assert otf.GetValue(0.0) == pytest.approx(0.0)

    def test_opacity_at_high_end_is_one(self):
        img = numpy_to_vtk_image(make_array(lo=0.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img, threshold=0.2)
        otf = vol.GetProperty().GetScalarOpacity()
        assert otf.GetValue(1000.0) == pytest.approx(1.0)

    def test_color_function_has_points(self):
        img = numpy_to_vtk_image(make_array(), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img)
        ctf = vol.GetProperty().GetRGBTransferFunction()
        assert ctf.GetSize() >= 4  # at least black, red, yellow, white anchors

    def test_threshold_zero_makes_ramp_start_at_lo(self):
        img = numpy_to_vtk_image(make_array(lo=0.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img, threshold=0.0)
        otf = vol.GetProperty().GetScalarOpacity()
        # At threshold=0 the ramp starts immediately, so midpoint should have opacity>0
        assert otf.GetValue(500.0) > 0.0


# ---------------------------------------------------------------------------
# build_ct_volume
# ---------------------------------------------------------------------------

class TestBuildCtVolume:
    def test_returns_vtk_volume(self):
        img = numpy_to_vtk_image(make_array(lo=-1000.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_ct_volume(img)
        assert isinstance(vol, vtk.vtkVolume)

    def test_has_mapper(self):
        img = numpy_to_vtk_image(make_array(lo=-1000.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_ct_volume(img)
        assert vol.GetMapper() is not None

    def test_shading_is_on(self):
        img = numpy_to_vtk_image(make_array(lo=-1000.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_ct_volume(img)
        assert vol.GetProperty().GetShade() == 1

    def test_opacity_max_is_bounded(self):
        """CT volumes use partial opacity (max ~0.4) to stay see-through."""
        img = numpy_to_vtk_image(make_array(lo=-1000.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_ct_volume(img)
        otf = vol.GetProperty().GetScalarOpacity()
        assert otf.GetValue(1000.0) <= 0.5


# ---------------------------------------------------------------------------
# update_pet_opacity
# ---------------------------------------------------------------------------

class TestUpdatePetOpacity:
    def test_updates_opacity_in_place(self):
        img = numpy_to_vtk_image(make_array(lo=0.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img, threshold=0.2)

        update_pet_opacity(vol, img, threshold=0.5)
        otf = vol.GetProperty().GetScalarOpacity()
        # Below new threshold (500 HU) should be transparent
        assert otf.GetValue(100.0) == pytest.approx(0.0)

    def test_high_threshold_keeps_most_values_transparent(self):
        img = numpy_to_vtk_image(make_array(lo=0.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img, threshold=0.2)

        update_pet_opacity(vol, img, threshold=0.8)
        otf = vol.GetProperty().GetScalarOpacity()
        assert otf.GetValue(500.0) == pytest.approx(0.0)

    def test_opacity_at_maximum_is_still_one(self):
        img = numpy_to_vtk_image(make_array(lo=0.0, hi=1000.0), (1.0, 1.0, 1.0))
        vol = build_pet_volume(img, threshold=0.2)

        update_pet_opacity(vol, img, threshold=0.5)
        otf = vol.GetProperty().GetScalarOpacity()
        assert otf.GetValue(1000.0) == pytest.approx(1.0)
