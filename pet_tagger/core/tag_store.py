"""In-memory tag state and JSON I/O for PET tagger."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Optional


SCHEMA_VERSION = "1.0"
TOOL_NAME = "PET-Tagger v1.0"
DATASET_NAME = "Lung-PET-CT-Dx"
SESSION_FILENAME = "session_tags.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def empty_tag() -> dict:
    return {
        "scan_quality": None,
        "tumor_present": False,
        "tumor_location": None,
        "uptake_pattern": None,
        "suv_max_estimate": None,
        "histology_label": "Unknown",
        "histology_source": "unknown",
        "reviewer_notes": "",
        "confidence_score": None,
        "tagged_by": "reviewer_1",
        "tagged_at": None,
        "last_modified": None,
    }


def tag_status(tag: dict) -> str:
    """Return 'untagged', 'in_progress', or 'tagged'."""
    required = ["scan_quality", "histology_label", "confidence_score"]
    filled = [k for k in required if tag.get(k) not in (None, "", "Unknown")]
    if not filled:
        return "untagged"
    if len(filled) < len(required):
        return "in_progress"
    return "tagged"


class TagStore:
    def __init__(self):
        self._cases: dict[str, dict] = {}  # case_id → full case record
        self._session_path: Optional[str] = None

    def set_session_path(self, dataset_folder: str) -> None:
        self._session_path = os.path.join(dataset_folder, SESSION_FILENAME)

    def add_case(self, case_id: str, dicom_folder: str, dicom_metadata: dict,
                 histology_label: str = "Unknown", histology_source: str = "unknown") -> None:
        if case_id not in self._cases:
            t = empty_tag()
            t["histology_label"] = histology_label
            t["histology_source"] = histology_source
            self._cases[case_id] = {
                "case_id": case_id,
                "dicom_folder": dicom_folder,
                "dicom_metadata": dicom_metadata,
                "tag": t,
                "tag_status": "untagged",
            }

    def get_case(self, case_id: str) -> Optional[dict]:
        return self._cases.get(case_id)

    def get_tag(self, case_id: str) -> Optional[dict]:
        case = self._cases.get(case_id)
        return case["tag"] if case else None

    def save_tag(self, case_id: str, tag_updates: dict) -> None:
        case = self._cases.get(case_id)
        if not case:
            return
        tag = case["tag"]
        tag.update(tag_updates)
        now = _now_iso()
        if tag.get("tagged_at") is None and tag_status(tag) == "tagged":
            tag["tagged_at"] = now
        tag["last_modified"] = now
        case["tag_status"] = tag_status(tag)

    def all_cases(self) -> list[dict]:
        return list(self._cases.values())

    def case_ids(self) -> list[str]:
        return list(self._cases.keys())

    def tagged_count(self) -> int:
        return sum(1 for c in self._cases.values() if c["tag_status"] == "tagged")

    def total_count(self) -> int:
        return len(self._cases)

    def export_json(self) -> dict:
        cases = list(self._cases.values())
        return {
            "export_metadata": {
                "tool": TOOL_NAME,
                "dataset": DATASET_NAME,
                "export_timestamp": _now_iso(),
                "total_cases": len(cases),
                "tagged_cases": self.tagged_count(),
                "schema_version": SCHEMA_VERSION,
            },
            "cases": cases,
        }

    def save_session(self) -> Optional[str]:
        if not self._session_path:
            return None
        data = self.export_json()
        with open(self._session_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
        return self._session_path

    def load_session(self) -> bool:
        """Load session from disk; returns True if loaded."""
        if not self._session_path or not os.path.exists(self._session_path):
            return False
        try:
            with open(self._session_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for case in data.get("cases", []):
                cid = case.get("case_id")
                if cid and cid in self._cases:
                    self._cases[cid]["tag"] = case.get("tag", empty_tag())
                    self._cases[cid]["tag_status"] = case.get("tag_status", "untagged")
            return True
        except Exception:
            return False

    def export_to_file(self, path: str) -> None:
        data = self.export_json()
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
