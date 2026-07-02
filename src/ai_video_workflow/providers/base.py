"""VideoGenerationProvider 抽象基类."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from ..models import ExportTask, GenerationRecord, GenerationStatus, ImportResult, Shot


class VideoGenerationProvider(ABC):
    """视频生成平台 Provider 抽象接口.

    所有视频生成平台适配器必须实现此接口。
    默认实现 "导出提示词 + 人工生成 + 导入结果" 流程。
    """

    def __init__(self, provider_name: str, config: dict[str, Any] | None = None) -> None:
        self.provider_name = provider_name
        self.config = config or {}

    @property
    def name(self) -> str:
        return self.config.get("name", self.provider_name)

    @property
    def enabled(self) -> bool:
        return self.config.get("enabled", False)

    # ------------------------------------------------------------------
    # 抽象接口
    # ------------------------------------------------------------------

    @abstractmethod
    def export_task(self, shot: Shot, project_id: str, aspect_ratio: str = "9:16",
                    model_name: str = "", **kwargs: Any) -> ExportTask:
        """导出提示词任务包.

        生成标准化的 ExportTask，包含正负提示词和参数，
        供用户在平台上手动生成。

        Args:
            shot: 镜头数据
            project_id: 项目ID
            aspect_ratio: 画幅
            model_name: 模型名称
            **kwargs: 额外参数

        Returns:
            ExportTask 对象
        """
        ...

    @abstractmethod
    def submit_task(self, task: ExportTask) -> GenerationRecord:
        """提交生成任务到平台.

        如果未配置合法 API，必须返回 manual mode 状态，
        不得伪装成功。

        Args:
            task: 导出任务

        Returns:
            GenerationRecord
        """
        ...

    @abstractmethod
    def poll_task(self, record: GenerationRecord) -> GenerationRecord:
        """轮询任务状态.

        Args:
            record: 生成记录

        Returns:
            更新后的生成记录
        """
        ...

    @abstractmethod
    def import_result(self, task: ExportTask, file_path: Path,
                      operator_notes: str = "") -> ImportResult:
        """导入生成结果.

        Args:
            task: 导出任务
            file_path: 视频/图片文件路径
            operator_notes: 操作备注

        Returns:
            ImportResult
        """
        ...

    @abstractmethod
    def normalize_parameters(self, raw_params: dict[str, Any]) -> dict[str, Any]:
        """将平台原始参数标准化.

        Args:
            raw_params: 平台返回的原始参数

        Returns:
            标准化参数
        """
        ...
