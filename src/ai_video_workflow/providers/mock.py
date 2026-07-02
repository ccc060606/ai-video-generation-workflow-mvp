"""Mock Provider — 测试用模拟生成器."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..models import ExportTask, GenerationRecord, GenerationStatus, ImportResult, Shot
from ..prompt_builder import BasePromptBuilder
from .base import VideoGenerationProvider


class MockProvider(VideoGenerationProvider):
    """Mock 视频生成器.

    用于测试和 demo，不依赖任何外部 API。
    使用固定种子生成确定性模拟结果。
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__("mock", config)
        self._prompt_builder = BasePromptBuilder()
        self._seed: int = 42
        if config:
            self._seed = config.get("default_seed", 42)

    # ------------------------------------------------------------------
    # 接口实现
    # ------------------------------------------------------------------

    def export_task(self, shot: Shot, project_id: str, aspect_ratio: str = "9:16",
                    model_name: str = "", **kwargs: Any) -> ExportTask:
        """生成模拟导出任务."""
        positive, negative = self._prompt_builder.build_all(shot, aspect_ratio)

        return ExportTask(
            project_id=project_id,
            shot_id=shot.shot_id,
            provider=self.provider_name,
            model_name=model_name or "mock-model-v1",
            provider_version="1.0.0",
            positive_prompt=positive,
            negative_prompt=negative,
            parameters={
                "duration_seconds": shot.duration,
                "aspect_ratio": aspect_ratio,
                "seed": self._seed,
                **kwargs,
            },
            aspect_ratio=aspect_ratio,
            duration_seconds=shot.duration,
        )

    def submit_task(self, task: ExportTask) -> GenerationRecord:
        """模拟提交任务（总是成功）."""
        run_id = f"mock_{uuid.uuid4().hex[:8]}"
        return GenerationRecord(
            project_id=task.project_id,
            shot_id=task.shot_id,
            run_id=run_id,
            provider=self.provider_name,
            provider_version="1.0.0",
            model_name=task.model_name,
            positive_prompt=task.positive_prompt,
            negative_prompt=task.negative_prompt,
            normalized_parameters=task.parameters,
            raw_parameters=task.parameters,
            random_seed=self._seed,
            generation_status=GenerationStatus.COMPLETED,
            generation_duration=2.5,
            output_file=f"mock://{run_id}/output.mp4",
            output_hash=hashlib.sha256(f"mock_{run_id}".encode()).hexdigest(),
            operator_notes="Mock 生成（测试数据）",
        )

    def poll_task(self, record: GenerationRecord) -> GenerationRecord:
        """Mock 轮询：立即标记完成."""
        record.generation_status = GenerationStatus.COMPLETED
        return record

    def import_result(self, task: ExportTask, file_path: Path,
                      operator_notes: str = "") -> ImportResult:
        """Mock 导入."""
        run_id = uuid.uuid4().hex[:8]
        mock_hash = hashlib.sha256(f"mock_import_{run_id}".encode()).hexdigest()

        return ImportResult(
            task_id=task.task_id,
            output_file=str(file_path) if file_path.exists() else f"mock://import/{run_id}.mp4",
            output_hash=mock_hash,
            generation_duration=1.0,
            operator_notes=operator_notes or "Mock 导入（测试数据）",
            status=GenerationStatus.IMPORTED,
        )

    def normalize_parameters(self, raw_params: dict[str, Any]) -> dict[str, Any]:
        """Mock 参数标准化."""
        return {
            "prompt": raw_params.get("prompt", ""),
            "negative_prompt": raw_params.get("negative_prompt", ""),
            "duration": raw_params.get("duration_seconds", 3),
            "aspect_ratio": raw_params.get("aspect_ratio", "9:16"),
            **{k: v for k, v in raw_params.items()
               if k not in ("prompt", "negative_prompt", "duration_seconds", "aspect_ratio")},
        }
