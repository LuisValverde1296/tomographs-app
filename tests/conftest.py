"""Shared pytest fixtures for PET Tagger tests."""

import os
import sys
import tempfile

import numpy as np
import pytest

# Make sure pet_tagger package is importable regardless of working directory
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pet_tagger"))


# ---------------------------------------------------------------------------
# DICOM fixture helpers
# ---------------------------------------------------------------------------

def make_dicom_slice(
    tmpdir: str,
    filename: str,
    modality: str = "CT",
    series_uid: str = "1.2.3.4.5",
    instance_number: int = 1,
    z_position: float = 0.0,
    rows: int = 16,
    cols: int = 16,
    pixel_value: int = 100,
) -> str:
    """Write a minimal synthetic DICOM file and return its path."""
    import pydicom
    from pydicom.dataset import Dataset, FileDataset
    from pydicom.sequence import Sequence
    from pydicom.uid import generate_uid, ExplicitVRLittleEndian

    file_meta = Dataset()
    file_meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.2"
    file_meta.MediaStorageSOPInstanceUID = generate_uid()
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = FileDataset(filename, {}, file_meta=file_meta, preamble=b"\0" * 128,
                     is_implicit_VR=False, is_little_endian=True)

    ds.SOPClassUID = "1.2.840.10008.5.1.4.1.1.2"
    ds.SOPInstanceUID = generate_uid()
    ds.Modality = modality
    ds.PatientID = "TEST001"
    ds.StudyDate = "20240101"
    ds.SeriesInstanceUID = series_uid
    ds.InstanceNumber = instance_number
    ds.ImagePositionPatient = [0.0, 0.0, z_position]
    ds.PixelSpacing = [1.0, 1.0]
    ds.SliceThickness = 5.0
    ds.RescaleSlope = 1.0
    ds.RescaleIntercept = -1000.0
    ds.Manufacturer = "TestMaker"
    ds.ManufacturerModelName = "TestScanner"

    ds.Rows = rows
    ds.Columns = cols
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"

    pixel_array = np.full((rows, cols), pixel_value, dtype=np.uint16)
    ds.PixelData = pixel_array.tobytes()

    fpath = os.path.join(tmpdir, filename)
    pydicom.dcmwrite(fpath, ds)
    return fpath


@pytest.fixture()
def tmp_dicom_dir(tmp_path):
    """A temp directory with a small synthetic CT series (5 slices)."""
    series_uid = "1.2.3.4.999"
    for i in range(5):
        make_dicom_slice(
            str(tmp_path),
            filename=f"slice_{i:03d}.dcm",
            modality="CT",
            series_uid=series_uid,
            instance_number=i + 1,
            z_position=float(i * 5),
            pixel_value=1000 + i * 10,
        )
    return tmp_path


@pytest.fixture()
def tmp_dicom_dir_nested(tmp_path):
    """Mirrors the TCIA nested layout: patient/study/series/*.dcm (5 CT slices)."""
    series_dir = tmp_path / "07990" / "40805"
    series_dir.mkdir(parents=True)
    series_uid = "1.2.3.4.888"
    for i in range(5):
        make_dicom_slice(
            str(series_dir),
            filename=f"slice_{i:03d}.dcm",
            modality="CT",
            series_uid=series_uid,
            instance_number=i + 1,
            z_position=float(i * 5),
        )
    return tmp_path


@pytest.fixture()
def tmp_multi_series_dir(tmp_path):
    """Temp dir with two CT series (simulates duplicate-modality case)."""
    for series_n, uid in enumerate(["1.2.3.4.100", "1.2.3.4.200"]):
        for i in range(3):
            make_dicom_slice(
                str(tmp_path),
                filename=f"s{series_n}_slice_{i}.dcm",
                modality="CT",
                series_uid=uid,
                instance_number=i + 1,
                z_position=float(i * 5),
            )
    return tmp_path
