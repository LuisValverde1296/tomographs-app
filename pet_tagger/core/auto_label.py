"""Infer histology label from folder/case name using Lung-PET-CT-Dx naming convention."""

import re

HISTOLOGY_MAP = {
    "A": "Adenocarcinoma",
    "B": "Small Cell Carcinoma",
    "E": "Large Cell Carcinoma",
    "G": "Squamous Cell Carcinoma",
}

HISTOLOGY_CODES = list(HISTOLOGY_MAP.keys())
HISTOLOGY_LABELS = list(HISTOLOGY_MAP.values()) + ["Unknown"]


def infer_histology(folder_name: str) -> tuple[str, str]:
    """
    Returns (label, source) where source is 'auto_filename' or 'unknown'.
    Lung_Dx-A0001 → 'Adenocarcinoma', 'auto_filename'
    """
    name = folder_name.upper()
    # Match pattern: Lung_Dx-<LETTER><digits> or similar
    match = re.search(r"[_\-\s]([ABEG])\d", name)
    if match:
        code = match.group(1)
        return HISTOLOGY_MAP.get(code, "Unknown"), "auto_filename"
    # Fallback: check if any code letter appears standalone
    for code, label in HISTOLOGY_MAP.items():
        if re.search(rf"\b{code}\b", name):
            return label, "auto_filename"
    return "Unknown", "unknown"
