"""即梦/Seedance Provider.

通过火山方舟官方视频生成 API 提交和查询 Seedance 任务。即梦网页端本身
不作为 API 调用目标；这里使用同属字节体系、官方开放的 Seedance 模型。
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from ..config import get_env
from ..models import ExportTask, GenerationRecord, GenerationStatus, ImportResult, Shot
from ..prompt_builder import JimengPromptBuilder
from .base import VideoGenerationProvider


class JimengProvider(VideoGenerationProvider):
    """即梦工作流适配器，使用火山方舟 Seedance 官方 API。"""

    _TASKS_ENDPOINT = "/contents/generations/tasks"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        config = config or {}
        super().__init__("jimeng", config)
        self._prompt_builder = JimengPromptBuilder(
            model_name=config.get("model_name", ""),
        )
        self._api_key = (
            config.get("api_key")
            or get_env("SEEDANCE_API_KEY")
            or get_env("JIMENG_API_KEY")
            or get_env("LLM_API_KEY")
        )
        self._api_base = (
            config.get("api_base")
            or get_env("SEEDANCE_API_BASE")
            or get_env("JIMENG_API_BASE")
            or get_env("LLM_API_BASE", "https://ark.cn-beijing.volces.com/api/v3")
        )
        self._model = (
            config.get("model_name")
            or get_env("SEEDANCE_MODEL")
            or get_env("JIMENG_MODEL")
        )
        self._timeout = int(config.get("timeout", 60))

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._api_base and self._model)

    def export_task(
        self,
        shot: Shot,
        project_id: str,
        aspect_ratio: str = "9:16",
        model_name: str = "",
        **kwargs: Any,
    ) -> ExportTask:
        positive = self._prompt_builder.build_positive(shot, aspect_ratio)
        negative = self._prompt_builder.build_negative(shot)
        return ExportTask(
            project_id=project_id,
            shot_id=shot.shot_id,
            provider=self.provider_name,
            model_name=model_name or self._model,
            provider_version="火山方舟 Seedance API",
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
        model_name = task.model_name or self._model
        if not self._api_key or not self._api_base or not model_name:
            return self._failed_record(task, "Seedance 未配置，请设置 API Key、API Base 和模型 ID")

        duration = self._normalize_duration(task.duration_seconds)
        prompt = self._build_api_prompt(task, duration)
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]

        image_url = str(task.parameters.get("image_url", "")).strip()
        if image_url:
            image_item: dict[str, Any] = {
                "type": "image_url",
                "image_url": {"url": image_url},
            }
            image_role = str(task.parameters.get("image_role", "")).strip()
            if image_role:
                image_item["role"] = image_role
            content.append(image_item)

        payload = {
            "model": model_name,
            "content": content,
            "return_last_frame": bool(task.parameters.get("return_last_frame", False)),
        }

        try:
            data = self._request_json("POST", self._TASKS_ENDPOINT, payload)
            task_id = str(data.get("id", ""))
            if not task_id:
                return self._failed_record(task, "Seedance 返回结果中缺少任务 ID")
            return GenerationRecord(
                project_id=task.project_id,
                shot_id=task.shot_id,
                run_id=task_id,
                provider=self.provider_name,
                provider_version="火山方舟 Seedance API",
                model_name=model_name,
                positive_prompt=task.positive_prompt,
                negative_prompt=task.negative_prompt,
                normalized_parameters={
                    "duration_seconds": duration,
                    "aspect_ratio": task.aspect_ratio,
                    "image_url": image_url,
                },
                raw_parameters={"task_id": task_id, "submit_response": data},
                generation_status=GenerationStatus.SUBMITTED,
            )
        except RuntimeError as exc:
            return self._failed_record(task, str(exc))

    def poll_task(self, record: GenerationRecord) -> GenerationRecord:
        if not record.run_id:
            record.generation_status = GenerationStatus.FAILED
            record.error_message = "缺少 Seedance 任务 ID"
            return record

        try:
            data = self._request_json("GET", f"{self._TASKS_ENDPOINT}/{record.run_id}")
        except RuntimeError as exc:
            record.error_message = str(exc)
            return record

        status = str(data.get("status", "")).lower()
        status_map = {
            "queued": GenerationStatus.SUBMITTED,
            "running": GenerationStatus.PROCESSING,
            "succeeded": GenerationStatus.COMPLETED,
            "failed": GenerationStatus.FAILED,
            "cancelled": GenerationStatus.FAILED,
        }
        record.generation_status = status_map.get(status, GenerationStatus.PROCESSING)
        record.raw_parameters["poll_response"] = data

        content = data.get("content") or {}
        if isinstance(content, dict):
            record.output_file = str(content.get("video_url", ""))
        if record.generation_status == GenerationStatus.FAILED:
            error = data.get("error") or {}
            if isinstance(error, dict):
                record.error_message = str(error.get("message") or error.get("code") or "任务失败")
            else:
                record.error_message = str(error or "任务失败")
        return record

    def import_result(
        self,
        task: ExportTask,
        file_path: Path,
        operator_notes: str = "",
    ) -> ImportResult:
        if not file_path.exists():
            return ImportResult(
                task_id=task.task_id,
                output_file=str(file_path),
                status=GenerationStatus.FAILED,
                error_message=f"文件不存在: {file_path}",
            )
        return ImportResult(
            task_id=task.task_id,
            output_file=str(file_path),
            output_hash=GenerationRecord.hash_file(file_path),
            operator_notes=operator_notes,
            status=GenerationStatus.IMPORTED,
        )

    def normalize_parameters(self, raw_params: dict[str, Any]) -> dict[str, Any]:
        return {
            "prompt": raw_params.get("prompt", ""),
            "negative_prompt": raw_params.get("negative_prompt", ""),
            "duration": self._normalize_duration(
                raw_params.get("duration", raw_params.get("duration_seconds", 5))
            ),
            "aspect_ratio": raw_params.get("aspect_ratio", "9:16"),
            "image_url": raw_params.get("image_url", ""),
        }

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = self._api_base.rstrip("/") + path
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Seedance HTTP {exc.code}: {detail[:300]}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Seedance 请求失败: {exc}") from exc

    def _build_api_prompt(self, task: ExportTask, duration: int) -> str:
        prompt = task.positive_prompt.strip()
        if task.negative_prompt.strip():
            prompt += f"。避免：{task.negative_prompt.strip()}"
        return f"{prompt} --ratio {task.aspect_ratio} --dur {duration}"

    @staticmethod
    def _normalize_duration(value: Any) -> int:
        try:
            duration = float(value)
        except (TypeError, ValueError):
            return 5
        return 10 if duration > 5 else 5

    def _failed_record(self, task: ExportTask, message: str) -> GenerationRecord:
        return GenerationRecord(
            project_id=task.project_id,
            shot_id=task.shot_id,
            provider=self.provider_name,
            provider_version="火山方舟 Seedance API",
            model_name=task.model_name or self._model,
            positive_prompt=task.positive_prompt,
            negative_prompt=task.negative_prompt,
            generation_status=GenerationStatus.FAILED,
            error_message=message,
        )
