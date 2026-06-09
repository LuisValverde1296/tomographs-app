"""Tests for core/tag_store.py — in-memory state, status logic, JSON I/O."""

import json
import os

import pytest
from core.tag_store import TagStore, tag_status, empty_tag, SCHEMA_VERSION, TOOL_NAME


# ---------------------------------------------------------------------------
# tag_status() pure function
# ---------------------------------------------------------------------------

class TestTagStatus:
    def test_all_none_is_untagged(self):
        assert tag_status(empty_tag()) == "untagged"

    def test_only_quality_is_in_progress(self):
        t = empty_tag()
        t["scan_quality"] = "Excellent"
        assert tag_status(t) == "in_progress"

    def test_quality_and_confidence_no_histology_is_in_progress(self):
        t = empty_tag()
        t["scan_quality"] = "Acceptable"
        t["confidence_score"] = 4
        # histology_label is still "Unknown"
        assert tag_status(t) == "in_progress"

    def test_all_required_fields_is_tagged(self):
        t = empty_tag()
        t["scan_quality"] = "Acceptable"
        t["histology_label"] = "Adenocarcinoma"
        t["confidence_score"] = 4
        assert tag_status(t) == "tagged"

    def test_histology_unknown_counts_as_missing(self):
        t = empty_tag()
        t["scan_quality"] = "Poor"
        t["histology_label"] = "Unknown"
        t["confidence_score"] = 2
        assert tag_status(t) == "in_progress"

    def test_empty_string_quality_is_untagged(self):
        t = empty_tag()
        t["scan_quality"] = ""
        assert tag_status(t) == "untagged"


# ---------------------------------------------------------------------------
# TagStore — basic CRUD
# ---------------------------------------------------------------------------

@pytest.fixture()
def store():
    s = TagStore()
    s.add_case("Lung_Dx-A0001", "/data/A0001", {}, "Adenocarcinoma", "auto_filename")
    s.add_case("Lung_Dx-B0001", "/data/B0001", {}, "Small Cell Carcinoma", "auto_filename")
    return s


class TestTagStoreBasics:
    def test_total_count(self, store):
        assert store.total_count() == 2

    def test_case_ids(self, store):
        assert set(store.case_ids()) == {"Lung_Dx-A0001", "Lung_Dx-B0001"}

    def test_get_case_returns_record(self, store):
        case = store.get_case("Lung_Dx-A0001")
        assert case is not None
        assert case["case_id"] == "Lung_Dx-A0001"
        assert case["tag"]["histology_label"] == "Adenocarcinoma"

    def test_get_case_missing_returns_none(self, store):
        assert store.get_case("nonexistent") is None

    def test_add_case_is_idempotent(self, store):
        store.add_case("Lung_Dx-A0001", "/other/path", {})
        assert store.total_count() == 2  # not added again

    def test_initial_tag_status_is_untagged(self, store):
        case = store.get_case("Lung_Dx-A0001")
        assert case["tag_status"] == "untagged"

    def test_tagged_count_starts_zero(self, store):
        assert store.tagged_count() == 0


# ---------------------------------------------------------------------------
# TagStore — save_tag and status transitions
# ---------------------------------------------------------------------------

class TestTagStoreSaveTag:
    def test_partial_save_sets_in_progress(self, store):
        store.save_tag("Lung_Dx-A0001", {"scan_quality": "Excellent"})
        assert store.get_case("Lung_Dx-A0001")["tag_status"] == "in_progress"

    def test_full_save_sets_tagged(self, store):
        store.save_tag("Lung_Dx-A0001", {
            "scan_quality": "Excellent",
            "histology_label": "Adenocarcinoma",
            "confidence_score": 5,
        })
        assert store.get_case("Lung_Dx-A0001")["tag_status"] == "tagged"
        assert store.tagged_count() == 1

    def test_tagged_at_set_on_first_complete(self, store):
        store.save_tag("Lung_Dx-A0001", {
            "scan_quality": "Acceptable",
            "histology_label": "Adenocarcinoma",
            "confidence_score": 3,
        })
        tag = store.get_tag("Lung_Dx-A0001")
        assert tag["tagged_at"] is not None

    def test_last_modified_always_updated(self, store):
        store.save_tag("Lung_Dx-A0001", {"scan_quality": "Poor"})
        tag = store.get_tag("Lung_Dx-A0001")
        assert tag["last_modified"] is not None

    def test_save_tag_on_missing_case_is_noop(self, store):
        store.save_tag("does_not_exist", {"scan_quality": "Poor"})  # must not raise

    def test_reviewer_notes_persisted(self, store):
        store.save_tag("Lung_Dx-A0001", {"reviewer_notes": "Clear focal uptake"})
        assert store.get_tag("Lung_Dx-A0001")["reviewer_notes"] == "Clear focal uptake"


# ---------------------------------------------------------------------------
# TagStore — JSON export shape
# ---------------------------------------------------------------------------

class TestTagStoreExport:
    def test_export_json_structure(self, store):
        data = store.export_json()
        assert "export_metadata" in data
        assert "cases" in data

    def test_export_metadata_fields(self, store):
        meta = store.export_json()["export_metadata"]
        assert meta["tool"] == TOOL_NAME
        assert meta["schema_version"] == SCHEMA_VERSION
        assert meta["total_cases"] == 2
        assert meta["tagged_cases"] == 0

    def test_export_tagged_count(self, store):
        store.save_tag("Lung_Dx-A0001", {
            "scan_quality": "Excellent",
            "histology_label": "Adenocarcinoma",
            "confidence_score": 5,
        })
        meta = store.export_json()["export_metadata"]
        assert meta["tagged_cases"] == 1

    def test_export_to_file_writes_valid_json(self, store, tmp_path):
        out = str(tmp_path / "export.json")
        store.export_to_file(out)
        with open(out) as f:
            data = json.load(f)
        assert len(data["cases"]) == 2


# ---------------------------------------------------------------------------
# TagStore — session persistence round-trip
# ---------------------------------------------------------------------------

class TestTagStoreSession:
    def test_save_and_load_session(self, store, tmp_path):
        store.set_session_path(str(tmp_path))
        store.save_tag("Lung_Dx-A0001", {
            "scan_quality": "Excellent",
            "histology_label": "Adenocarcinoma",
            "confidence_score": 5,
        })
        store.save_session()

        # New store, same cases registered, then load
        store2 = TagStore()
        store2.set_session_path(str(tmp_path))
        store2.add_case("Lung_Dx-A0001", "/data/A0001", {})
        store2.add_case("Lung_Dx-B0001", "/data/B0001", {})
        loaded = store2.load_session()

        assert loaded is True
        assert store2.get_case("Lung_Dx-A0001")["tag_status"] == "tagged"
        assert store2.get_tag("Lung_Dx-A0001")["scan_quality"] == "Excellent"

    def test_load_session_returns_false_when_no_file(self, tmp_path):
        store = TagStore()
        store.set_session_path(str(tmp_path))
        assert store.load_session() is False

    def test_load_session_ignores_unknown_case_ids(self, tmp_path):
        """Session file may contain cases not yet registered — must not crash."""
        store = TagStore()
        store.set_session_path(str(tmp_path))
        store.add_case("Lung_Dx-A0001", "/x", {})
        store.save_session()

        store2 = TagStore()
        store2.set_session_path(str(tmp_path))
        # Register a different case
        store2.add_case("Lung_Dx-B0001", "/y", {})
        result = store2.load_session()
        assert result is True  # loaded without error
        # B0001 tag unchanged (A0001 from session was ignored)
        assert store2.get_case("Lung_Dx-B0001")["tag_status"] == "untagged"

    def test_load_session_handles_corrupt_file(self, tmp_path):
        path = tmp_path / "session_tags.json"
        path.write_text("{ this is not valid json }")
        store = TagStore()
        store.set_session_path(str(tmp_path))
        assert store.load_session() is False  # graceful failure

    def test_save_session_returns_none_without_path(self):
        store = TagStore()
        assert store.save_session() is None
