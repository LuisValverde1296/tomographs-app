"""Tests for core/dicom_loader.py — DICOM discovery, grouping, and volume stacking."""

import os

import numpy as np
import pytest
from core.dicom_loader import load_dicom_folder, _find_dcm_files


# ---------------------------------------------------------------------------
# _find_dcm_files — recursive file discovery
# ---------------------------------------------------------------------------

class TestFindDcmFiles:
    def test_finds_flat_dcm_files(self, tmp_dicom_dir):
        files = _find_dcm_files(str(tmp_dicom_dir))
        assert len(files) == 5
        assert all(f.endswith(".dcm") for f in files)

    def test_finds_nested_dcm_files(self, tmp_dicom_dir_nested):
        files = _find_dcm_files(str(tmp_dicom_dir_nested))
        assert len(files) == 5

    def test_returns_sorted_paths(self, tmp_dicom_dir):
        files = _find_dcm_files(str(tmp_dicom_dir))
        assert files == sorted(files)

    def test_empty_directory_returns_empty(self, tmp_path):
        files = _find_dcm_files(str(tmp_path))
        assert files == []

    def test_ignores_non_dicom_files(self, tmp_path):
        (tmp_path / "readme.txt").write_text("not a dicom")
        (tmp_path / "data.csv").write_text("a,b,c")
        files = _find_dcm_files(str(tmp_path))
        assert files == []


# ---------------------------------------------------------------------------
# load_dicom_folder — flat directory
# ---------------------------------------------------------------------------

class TestLoadDicomFolderFlat:
    def test_loads_one_series(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        assert len(result.series) == 1

    def test_series_keyed_by_modality(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        assert "CT" in result.series

    def test_correct_slice_count(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        assert len(result.series["CT"].files) == 5

    def test_pixel_array_shape(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        arr = result.series["CT"].pixel_array
        assert arr is not None
        assert arr.shape == (5, 16, 16)

    def test_pixel_array_dtype_float32(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        assert result.series["CT"].pixel_array.dtype == np.float32

    def test_rescale_intercept_applied(self, tmp_dicom_dir):
        """Fixture sets pixel=1000+i*10, slope=1, intercept=-1000.
        Expected values per slice: 0, 10, 20, 30, 40."""
        result = load_dicom_folder(str(tmp_dicom_dir))
        arr = result.series["CT"].pixel_array
        expected = np.array([0, 10, 20, 30, 40], dtype=np.float32)
        for i, exp_val in enumerate(expected):
            assert np.allclose(arr[i], exp_val), f"Slice {i}: expected {exp_val}, got {arr[i, 0, 0]}"

    def test_metadata_extracted(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        s = result.series["CT"]
        assert s.patient_id == "TEST001"
        assert s.study_date == "20240101"
        assert s.modality == "CT"
        assert s.manufacturer == "TestMaker"

    def test_spacing_extracted(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        z, y, x = result.series["CT"].spacing
        assert z == pytest.approx(5.0)
        assert y == pytest.approx(1.0)
        assert x == pytest.approx(1.0)

    def test_slices_sorted_by_z(self, tmp_dicom_dir):
        """Slices must be sorted in ascending Z order."""
        result = load_dicom_folder(str(tmp_dicom_dir))
        import pydicom
        z_positions = [
            float(pydicom.dcmread(f).ImagePositionPatient[2])
            for f in result.series["CT"].files
        ]
        assert z_positions == sorted(z_positions)

    def test_no_warnings_on_clean_data(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        assert result.warnings == []

    def test_folder_stored_in_result(self, tmp_dicom_dir):
        result = load_dicom_folder(str(tmp_dicom_dir))
        assert result.folder == str(tmp_dicom_dir)


# ---------------------------------------------------------------------------
# load_dicom_folder — nested TCIA layout
# ---------------------------------------------------------------------------

class TestLoadDicomFolderNested:
    def test_finds_series_in_nested_layout(self, tmp_dicom_dir_nested):
        result = load_dicom_folder(str(tmp_dicom_dir_nested))
        assert "CT" in result.series
        assert result.series["CT"].pixel_array.shape[0] == 5


# ---------------------------------------------------------------------------
# load_dicom_folder — duplicate modalities
# ---------------------------------------------------------------------------

class TestLoadDicomFolderDuplicates:
    def test_two_ct_series_keyed_ct_and_ct_2(self, tmp_multi_series_dir):
        result = load_dicom_folder(str(tmp_multi_series_dir))
        assert "CT" in result.series
        assert "CT_2" in result.series

    def test_both_series_have_correct_slice_count(self, tmp_multi_series_dir):
        result = load_dicom_folder(str(tmp_multi_series_dir))
        assert len(result.series["CT"].files) == 3
        assert len(result.series["CT_2"].files) == 3


# ---------------------------------------------------------------------------
# load_dicom_folder — empty / missing
# ---------------------------------------------------------------------------

class TestLoadDicomFolderEdgeCases:
    def test_empty_directory_returns_warning(self, tmp_path):
        result = load_dicom_folder(str(tmp_path))
        assert result.series == {}
        assert len(result.warnings) > 0

    def test_non_dicom_files_produce_no_series(self, tmp_path):
        (tmp_path / "notes.txt").write_text("hello")
        result = load_dicom_folder(str(tmp_path))
        assert result.series == {}
