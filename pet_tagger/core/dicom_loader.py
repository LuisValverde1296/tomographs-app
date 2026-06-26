"""DICOM loading logic using pydicom. Groups files by series/modality."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError


@dataclass
class SeriesInfo:
    modality: str
    series_uid: str
    files: list[str] = field(default_factory=list)
    pixel_array: Optional[np.ndarray] = None  # shape: (slices, rows, cols)
    spacing: tuple[float, float, float] = (1.0, 1.0, 1.0)  # (z, y, x) in mm
    patient_id: str = ""
    study_date: str = ""
    manufacturer: str = ""
    scanner_model: str = ""
    rescale_slope: float = 1.0
    rescale_intercept: float = 0.0


@dataclass
class LoadResult:
    series: dict[str, SeriesInfo] = field(default_factory=dict)  # modality → SeriesInfo
    warnings: list[str] = field(default_factory=list)
    folder: str = ""


def _find_dcm_files(folder: str) -> list[str]:
    """Recursively find all DICOM files (.dcm or extensionless) under folder."""
    found = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for fname in sorted(files):
            ext = os.path.splitext(fname)[1].lower()
            if ext in (".dcm", "") :
                found.append(os.path.join(root, fname))
    return found


def load_dicom_folder(folder: str) -> LoadResult:
    """Load all DICOM files under folder (recursive), group by modality/series."""
    result = LoadResult(folder=folder)

    all_paths = _find_dcm_files(folder)
    if not all_paths:
        result.warnings.append("No DICOM files found (searched recursively).")
        return result

    dcm_files: list[tuple[str, pydicom.Dataset]] = []
    for fpath in all_paths:
        try:
            ds = pydicom.dcmread(fpath, stop_before_pixels=False, force=False)
            if not hasattr(ds, "Modality"):
                continue
            dcm_files.append((fpath, ds))
        except InvalidDicomError:
            continue
        except Exception as e:
            result.warnings.append(f"Skipped {os.path.basename(fpath)}: {e}")

    if not dcm_files:
        result.warnings.append("No valid DICOM files found in folder.")
        return result

    # Group by modality + series UID
    groups: dict[str, list[tuple[str, pydicom.Dataset]]] = {}
    for fpath, ds in dcm_files:
        modality = getattr(ds, "Modality", "UNKNOWN")
        series_uid = getattr(ds, "SeriesInstanceUID", modality)
        key = f"{modality}:{series_uid}"
        groups.setdefault(key, []).append((fpath, ds))

    for key, items in groups.items():
        modality = key.split(":")[0]
        series_uid = key.split(":", 1)[1]

        # Sort by ImagePositionPatient z or InstanceNumber
        def sort_key(item):
            ds = item[1]
            try:
                return float(ds.ImagePositionPatient[2])
            except Exception:
                try:
                    return int(ds.InstanceNumber)
                except Exception:
                    return 0

        items.sort(key=sort_key)

        files = [f for f, _ in items]
        ref_ds = items[0][1]

        info = SeriesInfo(
            modality=modality,
            series_uid=series_uid,
            files=files,
            patient_id=str(getattr(ref_ds, "PatientID", "")),
            study_date=str(getattr(ref_ds, "StudyDate", "")),
            manufacturer=str(getattr(ref_ds, "Manufacturer", "")),
            scanner_model=str(getattr(ref_ds, "ManufacturerModelName", "")),
        )

        # Extract spacing
        try:
            ps = ref_ds.PixelSpacing
            row_spacing = float(ps[0])
            col_spacing = float(ps[1])
        except Exception:
            row_spacing = col_spacing = 1.0

        try:
            slice_thickness = float(ref_ds.SliceThickness)
        except Exception:
            # Estimate from position difference
            if len(items) >= 2:
                try:
                    z0 = float(items[0][1].ImagePositionPatient[2])
                    z1 = float(items[1][1].ImagePositionPatient[2])
                    slice_thickness = abs(z1 - z0)
                except Exception:
                    slice_thickness = 1.0
            else:
                slice_thickness = 1.0

        info.spacing = (slice_thickness, row_spacing, col_spacing)

        # Build pixel volume
        slices = []
        for fpath, ds in items:
            try:
                arr = ds.pixel_array.astype(np.float32)
                slope = float(getattr(ds, "RescaleSlope", 1.0))
                intercept = float(getattr(ds, "RescaleIntercept", 0.0))
                arr = arr * slope + intercept
                if arr.ndim == 3:
                    # multiframe DICOM: each frame is an individual slice
                    slices.extend(arr)
                else:
                    slices.append(arr)
            except Exception as e:
                result.warnings.append(f"Pixel read error in {os.path.basename(fpath)}: {e}")

        if slices:
            info.pixel_array = np.stack(slices, axis=0)
            info.rescale_slope = float(getattr(ref_ds, "RescaleSlope", 1.0))
            info.rescale_intercept = float(getattr(ref_ds, "RescaleIntercept", 0.0))

        # Use modality as the dict key (PT, CT); suffix if duplicate
        mod_key = modality
        suffix = 2
        while mod_key in result.series:
            mod_key = f"{modality}_{suffix}"
            suffix += 1
        result.series[mod_key] = info

    return result
