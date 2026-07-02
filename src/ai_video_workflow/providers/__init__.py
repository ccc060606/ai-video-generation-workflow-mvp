"""AI 视频生成 Provider 适配器."""

from .base import VideoGenerationProvider
from .jimeng import JimengProvider
from .kling import KlingProvider
from .manual import ManualProvider
from .mock import MockProvider

__all__ = [
    "VideoGenerationProvider",
    "ManualProvider",
    "KlingProvider",
    "JimengProvider",
    "MockProvider",
]
