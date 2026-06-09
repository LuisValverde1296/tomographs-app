"""Tests for core/auto_label.py — histology inference from folder names."""

import pytest
from core.auto_label import infer_histology, HISTOLOGY_MAP, HISTOLOGY_LABELS


class TestInferHistology:
    # --- Standard Lung-PET-CT-Dx naming ---

    def test_adenocarcinoma_standard(self):
        label, src = infer_histology("Lung_Dx-A0001")
        assert label == "Adenocarcinoma"
        assert src == "auto_filename"

    def test_small_cell_standard(self):
        label, src = infer_histology("Lung_Dx-B0012")
        assert label == "Small Cell Carcinoma"
        assert src == "auto_filename"

    def test_large_cell_standard(self):
        label, src = infer_histology("Lung_Dx-E0003")
        assert label == "Large Cell Carcinoma"
        assert src == "auto_filename"

    def test_squamous_standard(self):
        label, src = infer_histology("Lung_Dx-G0055")
        assert label == "Squamous Cell Carcinoma"
        assert src == "auto_filename"

    # --- Case insensitivity ---

    def test_lowercase_input(self):
        label, src = infer_histology("lung_dx-a0001")
        assert label == "Adenocarcinoma"
        assert src == "auto_filename"

    def test_mixed_case(self):
        label, src = infer_histology("Lung_Dx-g0010")
        assert label == "Squamous Cell Carcinoma"

    # --- Edge cases ---

    def test_unknown_returns_unknown_source(self):
        label, src = infer_histology("Patient_001")
        assert label == "Unknown"
        assert src == "unknown"

    def test_empty_string(self):
        label, src = infer_histology("")
        assert label == "Unknown"
        assert src == "unknown"

    def test_high_case_id(self):
        label, src = infer_histology("Lung_Dx-A0265")
        assert label == "Adenocarcinoma"

    def test_all_codes_detected(self):
        """Every code in HISTOLOGY_MAP must be detectable via standard naming."""
        for code, expected_label in HISTOLOGY_MAP.items():
            folder = f"Lung_Dx-{code}0001"
            label, src = infer_histology(folder)
            assert label == expected_label, f"Failed for code {code}"
            assert src == "auto_filename"

    # --- Labels list completeness ---

    def test_histology_labels_includes_unknown(self):
        assert "Unknown" in HISTOLOGY_LABELS

    def test_histology_labels_includes_all_map_values(self):
        for label in HISTOLOGY_MAP.values():
            assert label in HISTOLOGY_LABELS
