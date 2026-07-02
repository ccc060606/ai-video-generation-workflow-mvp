"""Manifest 管理测试."""

import tempfile
from pathlib import Path

import pytest

from ai_video_workflow.manifest import ManifestManager
from ai_video_workflow.models import GenerationRecord, GenerationStatus


@pytest.fixture
def sample_records() -> list[GenerationRecord]:
    return [
        GenerationRecord(
            project_id="test_project",
            run_id="run_001",
            shot_id="shot_01",
            provider="mock",
            model_name="mock-v1",
            generation_status=GenerationStatus.COMPLETED,
            output_file="output/shot_01.mp4",
        ),
        GenerationRecord(
            project_id="test_project",
            run_id="run_002",
            shot_id="shot_02",
            provider="kling",
            model_name="kling-v1",
            generation_status=GenerationStatus.FAILED,
            error_message="测试错误",
        ),
        GenerationRecord(
            project_id="test_project",
            run_id="run_003",
            shot_id="shot_03",
            provider="mock",
            model_name="mock-v1",
            generation_status=GenerationStatus.IMPORTED,
            output_file="output/shot_03.mp4",
        ),
    ]


class TestManifestManager:
    def test_add_and_list_records(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            assert mm.count() == 3

    def test_get_record_by_run_id(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            found = mm.get_record("run_001")
            assert found is not None
            assert found.shot_id == "shot_01"

    def test_get_records_by_shot(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            records = mm.get_records_by_shot("shot_02")
            assert len(records) == 1
            assert records[0].provider == "kling"

    def test_get_records_by_status(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            completed = mm.get_completed_records()
            assert len(completed) == 2  # COMPLETED + IMPORTED

    def test_save_and_load_jsonl(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            mm.save_jsonl()

            # 加载到新实例
            mm2 = ManifestManager(Path(tmp))
            count = mm2.load_jsonl()
            assert count == 3
            assert mm2.get_record("run_001") is not None

    def test_save_csv(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            csv_path = mm.save_csv()
            assert csv_path.exists()
            content = csv_path.read_text(encoding="utf-8-sig")
            assert "run_001" in content
            assert "run_002" in content

    def test_statistics(self, sample_records):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            for r in sample_records:
                mm.add_record(r)
            stats = mm.get_statistics()
            assert stats["total"] == 3
            assert stats["completed"] == 2
            assert stats["failed"] == 1

    def test_empty_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            stats = mm.get_statistics()
            assert stats["total"] == 0
            assert mm.count() == 0

    def test_save_empty_csv_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            mm = ManifestManager(Path(tmp))
            csv_path = mm.save_csv()
            assert csv_path.exists()
