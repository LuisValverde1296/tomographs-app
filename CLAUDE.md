# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```powershell
# Install dependencies and create .venv
uv sync

# Run the application
uv run python pet_tagger/main.py
# or via the installed script entry point
uv run pet-tagger

# Syntax-check all source files without running the app
python -c "import ast, os; [ast.parse(open(os.path.join(r,f)).read()) for r,_,fs in os.walk('pet_tagger') for f in fs if f.endswith('.py')]"
```

The dataset lives at `lung_pet_ct_dx/` (not committed); open it via **File → Open Dataset Folder** at runtime.

```powershell
# Run tests (no display or real DICOM data required)
uv sync --dev
uv run pytest

# Single test file
uv run pytest tests/test_tag_store.py -v

# With coverage (covers pet_tagger/core only — ui/ is excluded)
uv run pytest --cov
```

## Module layout

```
pet_tagger/
  main.py              # QApplication entry point
  core/
    dicom_loader.py    # Recursive DICOM walk → SeriesInfo / LoadResult
    volume_builder.py  # numpy array → vtkImageData → vtkVolume (PET/CT)
    tag_store.py       # In-memory case registry + JSON session I/O
    auto_label.py      # Histology inference from folder names
  ui/
    main_window.py     # QMainWindow; owns TagStore, thread lifecycle, layout
    vtk_widget.py      # QWidget wrapping QVTKRenderWindowInteractor (3D+2D)
    case_list.py       # Scrollable QListWidget with status badges
    tagger_panel.py    # Right-panel form for tagging fields
```

All stylesheet constants (dark theme, accent `#e94560`) are defined at the top of the file that uses them — there is no shared theme module.

## Architecture

The app is a single-window PyQt6 desktop tool. `main.py` creates `QApplication` and `MainWindow`.

### Data flow through a case load

1. **`MainWindow._load_dataset_folder`** — scans the dataset root; each immediate sub-folder becomes one case registered in `TagStore`. DICOM files are **not read** at this stage.
2. **`MainWindow._on_case_selected`** — on list click, if not cached: spawns a `QThread` + `LoadWorker` to call `dicom_loader.load_dicom_folder` off the UI thread. Result is cached in `self._load_results[case_id]`.
3. **`dicom_loader.load_dicom_folder`** — walks the patient folder recursively (handles TCIA's `patient/study/series/*.dcm` nesting), reads every `.dcm` / extensionless file with pydicom, groups by `Modality:SeriesInstanceUID`, sorts slices by `ImagePositionPatient[2]` or `InstanceNumber`, applies `RescaleSlope/Intercept`, and stacks into a `(slices, rows, cols)` float32 numpy array per series. Returns `LoadResult` with `series` dict keyed by modality (`"CT"`, `"PT"`, `"CT_2"`, …).
4. **`volume_builder`** — converts a numpy array to `vtkImageData` via `numpy_to_vtk`. Builds a `vtkGPUVolumeRayCastMapper` + `vtkVolumeProperty`. PET uses a hot colormap (black→red→yellow→white) with a two-point opacity ramp controlled by a threshold fraction. CT uses a soft-tissue HU window (WW=400, WL=40).
5. **`VtkWidget`** — owns one permanent `vtkRenderer` (`self._ren`). **3D mode**: volumes are added to `self._ren`. **2D mode**: `self._ren` is removed from the render window, `vtkImageViewer2` installs its own renderer; on return to 3D the viewer's renderer is removed and `self._ren` is re-added. Wheel observer tags are stored and removed on exit to prevent accumulation.

### Tag persistence

`TagStore` holds all case records in memory. On every **Save Tag** click, `save_session()` writes `session_tags.json` into the dataset folder. On `_load_dataset_folder`, `load_session()` reads it back and patches matching case IDs. **Export All Tags** writes a standalone JSON anywhere the user chooses.

Tag status (`untagged` / `in_progress` / `tagged`) is derived live from three required fields: `scan_quality`, `histology_label` (not `"Unknown"`), and `confidence_score`.

### Key design constraints

- **VTK render window ownership**: `vtkImageViewer2` takes over the render window on setup. Always call `_teardown_image_viewer()` before switching back to 3D — it removes the viewer's renderer and re-adds `self._ren`. Skipping this leaves a stale renderer in the window and breaks all subsequent 3D rendering.
- **Thread lifetime**: `QThread` + worker pairs are kept in `self._active_threads` until the thread quits; without this they are garbage-collected mid-run.
- **Histology auto-detection**: `auto_label.infer_histology` parses folder names matching `Lung_Dx-<A|B|E|G><digits>` — A=Adenocarcinoma, B=Small Cell, E=Large Cell, G=Squamous. `HISTOLOGY_LABELS` from this module is the single source of truth consumed by `TaggerPanel`'s combo box.
- **Duplicate modalities**: if a patient folder contains two CT series, they are keyed `"CT"` and `"CT_2"` in `LoadResult.series`. The viewer currently only exposes `"PT"` and `"CT"` (first of each).
- **`TaggerPanel._loading` flag**: set to `True` during `load_case()` to suppress form signals while programmatically populating fields from stored tag data.
- **Keyboard shortcuts in VtkWidget**: `R` resets camera; `I` toggles between PET and CT volumes (3D mode only). These are wired via a `KeyPressEvent` observer on the VTK interactor, not through Qt.

## Tests

Tests in `tests/` require no display and no real DICOM files. `conftest.py` provides three fixtures that synthesize valid DICOM using pydicom:

- `tmp_dicom_dir` — flat layout, 5 CT slices
- `tmp_dicom_dir_nested` — TCIA nested layout (`patient/study/series/*.dcm`), 5 CT slices
- `tmp_multi_series_dir` — two CT series in one folder (tests duplicate-modality keying)

`make_dicom_slice()` in `conftest.py` is the helper used to build individual synthetic slices; call it directly in new tests that need custom modality, spacing, or pixel values.
