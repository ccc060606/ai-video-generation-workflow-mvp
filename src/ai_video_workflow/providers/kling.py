"""可灵（Kling）Provider 适配器框架.

注意：此为适配器骨架，不包含真实 API 调用。
获得合法可灵 API 后，在此文件中实现真实接口。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..models import ExportTask, GenerationRecord, GenerationStatus, ImportResult, Shot
from ..prompt_builder import KlingPromptBuilder
from .base import VideoGenerationProvider


class KlingProvider(VideoGenerationProvider):
    """可灵视频生成平台适配器.

    当前状态：骨架实现，需要合法 API 才能工作。

    接入步骤：
    1. 在 .env 中设置 KLING_API_KEY, KLING_API_BASE, KLING_MODEL
    2. 在 configs/providers.yaml 中设置 kling.enabled: true
    3. 实现 _call_api() 方法
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        super().__init__("kling", config)
        self._prompt_builder = KlingPromptBuilder(
            model_name=config.get("model_name", "") if config else "",
        )
        self._api_key: str = ""
        self._api_base: str = ""
        self._model: str = ""

    def _has_valid_api(self) -> bool:
        """检查是否配置了合法 API."""
        return bool(self._api_key and self._api_base)

    def export_task(self, shot: Shot, project_id: str, aspect_ratio: str = "9:16",
                    model_name: str = "", **kwargs: Any) -> ExportTask:
        """导出可灵格式提示词任务包."""
        positive = self._prompt_builder.build_positive(shot, aspect_ratio)
        negative = self._prompt_builder.build_negative(shot)

        return ExportTask(
            project_id=project_id,
            shot_id=shot.shot_id,
            provider=self.provider_name,
            model_name=model_name or self._model or "kling",
            provider_version="",
            positive_prompt=positive,
            negative_prompt=negative,
            parameters={
                "duration_seconds": shot.duration,
                "aspect_ratio": aspect_ratio,
                **kwargs,
            },
            aspect_ratio=aspect_ratio,
            duration_seconds=shot.duration,
        )

    def submit_task(self, task: ExportTask) -> GenerationRecord:
        """提交任务到可灵平台.

        如果未配置合法 API，返回 manual mode required。
        """
        if not self._has_valid_api():
            return GenerationRecord(
                project_id=task.project_id,
                shot_id=task.shot_id,
                provider=self.provider_name,
                model_name=task.model_name,
                positive_prompt=task.positive_prompt,
                negative_prompt=task.negative_prompt,
                generation_status=GenerationStatus.FAILED,
                error_message=(
                    "可灵 API 未配置。请设置 KLING_API_KEY 环境变量，"
                    "或使用 ManualProvider 手动生成。"
                ),
            )

        # TODO: 实现真实 API 调用
        # response = self._call_api(task)
        return GenerationRecord(
            project_id=task.project_id,
            shot_id=task.shot_id,
            provider=self.provider_name,
            model_name=task.model_name,
            positive_prompt=task.positive_prompt,
            negative_prompt=task.negative_prompt,
            generation_status=GenerationStatus.FAILED,
            error_message="API 调用尚未实现（骨架适配器）",
        )

    def poll_task(self, record: GenerationRecord) -> GenerationRecord:
        """轮询可灵任务状态."""
        if not self._has_valid_api():
            return record
        # TODO: 实现真实轮询
        return record

    def import_result(self, task: ExportTask, file_path: Path,
                      operator_notes: str = "") -> ImportResult:
        """导入可灵生成结果."""
        if not file_path.exists():
            return ImportResult(
                task_id=task.task_id,
                output_file=str(file_path),
                status=GenerationStatus.FAILED,
                error_message=f"文件不存在: {file_path}",
            )

        output_hash = GenerationRecord.hash_file(file_path)

        return ImportResult(
            task_id=task.task_id,
            output_file=str(file_path),
            output_hash=output_hash,
            operator_notes=operator_notes,
            status=GenerationStatus.IMPORTED,
        )

    def normalize_parameters(self, raw_params: dict[str, Any]) -> dict[str, Any]:
        """标准化可灵参数."""
        # 保留原始参数，并提取已知字段
        normalized: dict[str, Any] = {
            "prompt": raw_params.get("prompt", ""),
            "negative_prompt": raw_params.get("negative_prompt", ""),
            "duration": raw_params.get("duration", raw_params.get("duration_seconds", 3)),
            "aspect_ratio": raw_params.get("aspect_ratio", "9:16"),
        }
        # 保留所有未知字段
        for k, v in raw_params.items():
            if k not in normalized:
                normalized[k] = v
        return normalized
