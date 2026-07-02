"""手动导入 Provider.

导出提示词任务包，用户在可灵/即梦平台手动生成后导入结果。
这是默认的、不需要 API Key 的工作方式。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..models import ExportTask, GenerationRecord, GenerationStatus, ImportResult, Shot
from ..prompt_builder import BasePromptBuilder
from .base import VideoGenerationProvider


class ManualProvider(VideoGenerationProvider):
    """手动导入适配器.

    工作流程：
    1. export_task() — 导出提示词任务包（JSON 文件）
    2. 用户在平台上手动生成视频
    3. import_result() — 用户导入生成结果

    不需要任何 API Key。
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__("manual", config)
        self._prompt_builder = BasePromptBuilder()
        self._export_dir: Path | None = None

    def set_export_dir(self, directory: Path) -> None:
        """设置任务导出目录."""
        self._export_dir = directory
        directory.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 接口实现
    # ------------------------------------------------------------------

    def export_task(self, shot: Shot, project_id: str, aspect_ratio: str = "9:16",
                    model_name: str = "", **kwargs: Any) -> ExportTask:
        """导出提示词任务包.

        Args:
            shot: 镜头数据（需已填充 positive_prompt 和 negative_prompt）
            project_id: 项目ID
            aspect_ratio: 画幅
            model_name: 模型名称（如 kling-v1, jimeng-v2）
            **kwargs: 额外参数

        Returns:
            ExportTask
        """
        positive, negative = self._prompt_builder.build_all(
            shot, aspect_ratio, extra_params=kwargs
        )

        duration = shot.duration if shot.duration > 0 else 3.0

        task = ExportTask(
            project_id=project_id,
            shot_id=shot.shot_id,
            provider=self.provider_name,
            model_name=model_name or "用户指定",
            provider_version="",
            positive_prompt=positive,
            negative_prompt=negative,
            parameters={
                "duration_seconds": duration,
                "aspect_ratio": aspect_ratio,
                "camera_movement": shot.camera_movement,
                "movement_speed": shot.movement_speed,
                "shot_size": shot.shot_size,
                **kwargs,
            },
            aspect_ratio=aspect_ratio,
            duration_seconds=duration,
            notes=f"请在平台手动生成此镜头。提示词已优化。镜头ID: {shot.shot_id}",
        )

        # 保存到文件
        if self._export_dir:
            task_path = self._export_dir / f"{task.task_id}.json"
            with open(task_path, "w", encoding="utf-8") as f:
                f.write(task.model_dump_json(indent=2, ensure_ascii=False))

        return task

    def submit_task(self, task: ExportTask) -> GenerationRecord:
        """手动模式：不会真正提交.

        返回标记为 exported 的记录，提示用户手动操作。
        """
        return GenerationRecord(
            project_id=task.project_id,
            shot_id=task.shot_id,
            run_id=f"manual_{uuid.uuid4().hex[:8]}",
            provider=self.provider_name,
            model_name=task.model_name,
            positive_prompt=task.positive_prompt,
            negative_prompt=task.negative_prompt,
            normalized_parameters=task.parameters,
            raw_parameters=task.parameters,
            generation_status=GenerationStatus.EXPORTED,
            operator_notes="手动模式：请将提示词复制到平台，生成后将结果文件导入",
        )

    def poll_task(self, record: GenerationRecord) -> GenerationRecord:
        """手动模式无需轮询."""
        return record

    def import_result(self, task: ExportTask, file_path: Path,
                      operator_notes: str = "") -> ImportResult:
        """导入手动生成的结果.

        Args:
            task: 导出任务
            file_path: 生成的视频/图片文件
            operator_notes: 用户备注（如使用的模型版本、参数等）

        Returns:
            ImportResult
        """
        if not file_path.exists():
            return ImportResult(
                task_id=task.task_id,
                output_file=str(file_path),
                status=GenerationStatus.FAILED,
                error_message=f"文件不存在: {file_path}",
            )

        # 计算哈希
        output_hash = GenerationRecord.hash_file(file_path)

        return ImportResult(
            task_id=task.task_id,
            output_file=str(file_path),
            output_hash=output_hash,
            operator_notes=operator_notes,
            status=GenerationStatus.IMPORTED,
        )

    def normalize_parameters(self, raw_params: dict[str, Any]) -> dict[str, Any]:
        """手动模式的参数即为用户填写的参数，直接返回."""
        return raw_params
