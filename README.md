# PET Tagger — Lung-PET-CT-Dx

A desktop application for visualizing and tagging PET/CT DICOM volumes from the [TCIA Lung-PET-CT-Dx dataset](https://wiki.cancerimagingarchive.net/pages/viewpage.action?pageId=70224216). Built for medical researchers who need to review volumetric scans and annotate them with histology labels, scan quality, and tumor characteristics.

![Python](https://img.shields.io/badge/Python-3.13-blue)
![PyQt6](https://img.shields.io/badge/PyQt6-6.9+-green)
![VTK](https://img.shields.io/badge/VTK-9.4+-orange)

---

## Requirements

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) package manager

---

## Installation

```powershell
git clone https://github.com/LuisValverde1296/tomographs-app.git
cd tomographs-app
uv sync
```

---

## Running the App

```powershell
uv run python pet_tagger/main.py
# or via the script entry point
uv run pet-tagger
```

---

## How to Use

### 1. Open a Dataset

Go to **File → Open Dataset Folder** (`Ctrl+O`) and select the root of your Lung-PET-CT-Dx download. The app expects the standard TCIA/NBIA layout:

```
lung_pet_ct_dx/
├── Lung_Dx-A0001/
│   └── <study_uid>/
│       └── <series_uid>/
│           ├── slice_001.dcm
│           └── ...
├── Lung_Dx-B0001/
└── ...
```

Each immediate sub-folder of the root becomes one **case** in the list on the right. DICOM files are **not read** at this stage — loading happens on demand when you select a case.

### 2. Visualize a Case

Click any case in the list. The app loads its DICOM files in a background thread and renders them as a 3D volume on the left panel.

| Control | Action |
|---|---|
| Left-click + drag | Rotate |
| Right-click + drag | Zoom |
| Middle-click + drag | Pan |
| Scroll wheel | Zoom (3D) / Next-Prev slice (2D) |
| `R` | Reset camera |
| `I` | Toggle PET ↔ CT volume |

**Intensity threshold slider** — adjusts where the PET opacity ramp begins. Drag right to hide low-uptake tissue and isolate high-uptake regions (e.g. tumors).

**View mode buttons** — switch between:
- **3D** — full GPU ray-cast volume
- **Axial** — transverse slices (XY plane)
- **Coronal** — front-to-back slices (XZ plane)
- **Sagittal** — left-right slices (YZ plane)

In 2D modes, scroll the mouse wheel to move through slices. The status bar shows the current slice index.

### 3. Tag a Case

The right panel contains the tagging form for the selected case:

| Field | Description |
|---|---|
| **Scan Quality** | Excellent / Acceptable / Poor / Unusable |
| **Tumor visible in PET** | Checkbox — reveals location, uptake pattern, and SUV max estimate fields |
| **Histology label** | Auto-filled from folder name (e.g. `Lung_Dx-A0001` → Adenocarcinoma). Can be overridden |
| **Reviewer notes** | Free text, max 500 characters |
| **Confidence score** | 1 (Uncertain) to 5 (Confident) |

Each case in the list shows a status badge:
- 🔴 Untagged — no required fields filled
- 🟡 In Progress — some fields filled
- 🟢 Tagged — scan quality, histology, and confidence all set

Click **Save Tag** to persist the tag. The app auto-saves to `session_tags.json` in the dataset folder and reloads it the next time you open the same folder.

### 4. Export

- **File → Export Tags** (`Ctrl+E`) — saves a standalone JSON with all cases and tags to a location of your choice.
- **Export All Tags** button in the tagger panel — same action.

---

## JSON Export Format

```json
{
  "export_metadata": {
    "tool": "PET-Tagger v1.0",
    "dataset": "Lung-PET-CT-Dx",
    "export_timestamp": "2024-01-01T00:00:00+00:00",
    "total_cases": 310,
    "tagged_cases": 42,
    "schema_version": "1.0"
  },
  "cases": [
    {
      "case_id": "Lung_Dx-A0001",
      "dicom_folder": "/path/to/Lung_Dx-A0001",
      "dicom_metadata": {
        "patient_id": "...",
        "study_date": "20200101",
        "modality": "CT",
        "slice_count": 64,
        "voxel_spacing_mm": [5.0, 0.84, 0.84],
        "manufacturer": "...",
        "scanner_model": "..."
      },
      "tag": {
        "scan_quality": "Acceptable",
        "tumor_present": true,
        "tumor_location": "Lung Upper Lobe",
        "uptake_pattern": "Focal",
        "suv_max_estimate": 12,
        "histology_label": "Adenocarcinoma",
        "histology_source": "auto_filename",
        "reviewer_notes": "...",
        "confidence_score": 4,
        "tagged_by": "reviewer_1",
        "tagged_at": "2024-01-01T00:00:00+00:00",
        "last_modified": "2024-01-01T00:00:00+00:00"
      },
      "tag_status": "tagged"
    }
  ]
}
```

---

## Running Tests

```powershell
# Install dev dependencies and run all tests
uv sync --dev
uv run pytest

# With coverage report
uv run pytest --cov

# Run a single test file
uv run pytest tests/test_tag_store.py -v

# Run a single test
uv run pytest tests/test_tag_store.py::TestTagStatus::test_all_required_fields_is_tagged -v
```

Tests cover all core modules (`auto_label`, `dicom_loader`, `tag_store`, `volume_builder`) without requiring a display or real DICOM data — synthetic DICOM files are generated in `tests/conftest.py`.

---

## Architecture

```
pet_tagger/
├── main.py              QApplication entry point
├── core/
│   ├── dicom_loader.py  DICOM discovery + numpy volume stacking
│   ├── volume_builder.py numpy array → vtkImageData + transfer functions
│   ├── tag_store.py     In-memory tag state + JSON session I/O
│   └── auto_label.py    Folder name → histology label inference
└── ui/
    ├── main_window.py   QMainWindow: layout, menus, threading, case orchestration
    ├── vtk_widget.py    VTK QWidget: 3D ray-cast + 2D slice modes
    ├── tagger_panel.py  Right-panel tagging form
    └── case_list.py     Scrollable case list with status badges
```

### Data flow: case load

```
User clicks case
  → MainWindow._on_case_selected
  → QThread + LoadWorker
      → dicom_loader.load_dicom_folder (recursive os.walk)
          → pydicom reads each .dcm
          → groups by Modality:SeriesInstanceUID
          → sorts slices by ImagePositionPatient[2]
          → applies RescaleSlope / RescaleIntercept
          → stacks into (slices, rows, cols) float32 array
          → returns LoadResult{series: {"CT": SeriesInfo, "PT": SeriesInfo, ...}}
  → MainWindow._display_series
      → volume_builder.numpy_to_vtk_image → vtkImageData
      → volume_builder.build_ct_volume / build_pet_volume → vtkVolume
      → VtkWidget.load_series → adds volume to vtkRenderer → Render()
```

### 3D rendering pipeline

VTK renders volumes using **GPU ray casting** (`vtkGPUVolumeRayCastMapper`). For each pixel on screen, a ray is cast through the `vtkImageData` cube. At each sample point along the ray, two transfer functions map the scalar intensity to a visual result:

- **Color** (`vtkColorTransferFunction`):
  - CT → grayscale, windowed at WW=400 / WL=40 HU (soft tissue)
  - PET → hot colormap: black → red → orange → yellow → white
- **Opacity** (`vtkPiecewiseFunction`): values below the threshold are fully transparent; the ramp rises to opaque over the next 15% of the intensity range. The **threshold slider** moves this ramp in real time by calling `update_pet_opacity`.

### 3D ↔ 2D renderer swap

`vtkImageViewer2` (used for axial/coronal/sagittal views) installs its **own renderer** into the render window, displacing the 3D one. `VtkWidget` manages this explicitly:

- **Enter 2D**: `RemoveRenderer(self._ren)` → create `vtkImageViewer2` → `SetupInteractor`
- **Exit 2D**: `RemoveRenderer(viewer_ren)` → `AddRenderer(self._ren)` → rebuild 3D scene

Wheel observer tags are stored and removed on each 2D exit to prevent accumulation across mode switches.

### Tag status logic

A case transitions through three states based on exactly three required fields:

| State | Condition |
|---|---|
| `untagged` | None of the required fields are filled |
| `in_progress` | At least one but not all required fields are filled |
| `tagged` | `scan_quality` ≠ None, `histology_label` ≠ "Unknown", `confidence_score` ≠ None |

### Session persistence

`TagStore.save_session()` writes `session_tags.json` into the dataset folder on every Save Tag click. On `_load_dataset_folder`, `load_session()` reads it back and patches matching `case_id` entries. Only cases already registered in memory are patched — unknown IDs in the file are silently skipped.

---

## Dataset Citation

Yilmaz E, et al. *Lung-PET-CT-Dx.* The Cancer Imaging Archive. 2021.
https://doi.org/10.7937/TCIA.2020.NNC2-0461

License: [Creative Commons Attribution 4.0 (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)
