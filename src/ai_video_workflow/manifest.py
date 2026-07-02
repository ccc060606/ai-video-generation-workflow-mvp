"""生成记录管理和清单导出."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .models import GenerationRecord, GenerationStatus


class ManifestManager:
    """生成记录清单管理器.

    管理 GenerationRecord 的增删改查，支持 JSONL 和 CSV 导出。
    """

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = Path(project_dir)
        self.records: list[GenerationRecord] = []
        self._manifest_path = self.project_dir / "manifest.jsonl"

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def add_record(self, record: GenerationRecord) -> None:
        """添加生成记录."""
        self.records.append(record)

    def get_record(self, run_id: str) -> GenerationRecord | None:
        """按 run_id 查找."""
        for r in self.records:
            if r.run_id == run_id:
                return r
        return None

    def get_records_by_shot(self, shot_id: str) -> list[GenerationRecord]:
        """按 shot_id 筛选."""
        return [r for r in self.records if r.shot_id == shot_id]

    def get_records_by_status(self, status: GenerationStatus) -> list[GenerationRecord]:
        """按状态筛选."""
        return [r for r in self.records if r.generation_status == status]

    def get_completed_records(self) -> list[GenerationRecord]:
        """获取所有已完成的记录."""
        return [
            r for r in self.records
            if r.generation_status in (
                GenerationStatus.COMPLETED,
                GenerationStatus.IMPORTED,
            )
        ]

    def list_all(self) -> list[GenerationRecord]:
        """返回所有记录."""
        return self.records

    def count(self) -> int:
        """记录数量."""
        return len(self.records)

    # ------------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------------

    def save_jsonl(self, path: Path | None = None) -> Path:
        """保存为 JSONL 格式.

        Args:
            path: 输出路径，默认为 manifest.jsonl

        Returns:
            保存的文件路径
        """
        output = path or self._manifest_path
        output.parent.mkdir(parents=True, exist_ok=True)
        with open(output, "w", encoding="utf-8") as f:
            for record in self.records:
                f.write(record.model_dump_json(ensure_ascii=False) + "\n")
        return output

    def load_jsonl(self, path: Path | None = None) -> int:
        """从 JSONL 加载.

        Returns:
            加载的记录数
        """
        input_path = path or self._manifest_path
        if not input_path.exists():
            return 0

        self.records = []
        with open(input_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    data = json.loads(line)
                    self.records.append(GenerationRecord(**data))
        return len(self.records)

    def save_csv(self, path: Path | None = None) -> Path:
        """导出为 CSV.

        Args:
            path: 输出路径

        Returns:
            保存的文件路径
        """
        output = path or (self.project_dir / "manifest.csv")
        output.parent.mkdir(parents=True, exist_ok=True)

        if not self.records:
            with open(output, "w", encoding="utf-8-sig", newline="") as f:
                f.write("")
            return output

        # 展平字段
        fieldnames = [
            "project_id", "experiment_id", "run_id", "shot_id",
            "provider", "provider_version", "model_name",
            "creation_time", "generation_status", "generation_duration",
            "output_file", "output_hash", "random_seed",
            "positive_prompt", "negative_prompt",
            "error_message", "operator_notes",
        ]

        with open(output, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for record in self.records:
                row = record.model_dump()
                # JSON 序列化嵌套字段
                for key in ("normalized_parameters", "raw_parameters", "evaluation_scores"):
                    if key in row:
                        row[key] = json.dumps(row[key], ensure_ascii=False)
                writer.writerow(row)

        return output

    def to_dataframe(self):
        """转换为 pandas DataFrame."""
        import pandas as pd
        if not self.records:
            return pd.DataFrame()
        return pd.DataFrame([r.model_dump() for r in self.records])

    # ------------------------------------------------------------------
    # 统计
    # ------------------------------------------------------------------

    def get_statistics(self) -> dict[str, Any]:
        """获取生成统计."""
        total = len(self.records)
        if total == 0:
            return {"total": 0}

        status_counts: dict[str, int] = {}
        for r in self.records:
            s = r.generation_status.value
            status_counts[s] = status_counts.get(s, 0) + 1

        completed = status_counts.get("completed", 0) + status_counts.get("imported", 0)
        failed = status_counts.get("failed", 0)

        return {
            "total": total,
            "completed": completed,
            "failed": failed,
            "success_rate": completed / total if total > 0 else 0,
            "by_status": status_counts,
            "by_provider": self._count_by("provider"),
            "by_model": self._count_by("model_name"),
        }

    def _count_by(self, field: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for r in self.records:
            val = getattr(r, field, "") or "unknown"
            counts[val] = counts.get(val, 0) + 1
        return counts
