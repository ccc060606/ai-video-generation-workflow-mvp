"""提示词生成模块.

为可灵和即梦平台生成视频生成的正向和负面提示词。
每个镜头用不同的话术模板，避免千篇一律。
"""

from __future__ import annotations

import re
from typing import Any

from .models import Shot


class BasePromptBuilder:
    """提示词构建基类 — 每个镜头位置用不同话术风格."""

    # 通用负面提示词
    DEFAULT_NEGATIVE: list[str] = [
        "产品结构变形", "Logo错误", "文字乱码", "多余部件",
        "手指异常", "闪烁", "画面抖动", "瞬移", "物体穿模",
        "运动轨迹突变", "低清晰度", "过度锐化", "色彩漂移",
        "画面撕裂", "伪影", "水印", "文字",
    ]

    # 5 个镜头位置各用不同的话术模板
    _SHOT_TEMPLATES: list[dict[str, Any]] = [
        {   # 镜头0: 开场钩子 — 冲击力强，快节奏
            "style": "冲击力开场",
            "template": (
                "{product}，{action}，{scene}。"
                "{shot_size}{camera_movement}，{lighting}，{color}。"
                "{quality}，竖屏视频。"
            ),
        },
        {   # 镜头1: 产品展示 — 突出质感
            "style": "产品展示",
            "template": (
                "{product}产品特写，置于{scene}中。"
                "{action}，{camera_movement}。"
                "{lighting}勾勒{color}质感，{shot_size}构图。"
                "画面干净简约，突出产品本身，{quality}。"
            ),
        },
        {   # 镜头2: 功能特写 — 微距细节
            "style": "微距特写",
            "template": (
                "微距镜头：{product}细节。"
                "{action}。"
                "{lighting}下{shot_size}拍摄，{color}。"
                "{camera_movement}，强调产品质地和光泽，{quality}。"
            ),
        },
        {   # 镜头3: 生活场景 — 真实自然
            "style": "生活场景",
            "template": (
                "{product}融入{scene}，自然生活感画面。"
                "{action}。"
                "{lighting}，{shot_size}构图，{color}氛围。"
                "真实使用场景，电影感画面，{quality}竖屏。"
            ),
        },
        {   # 镜头4: 品牌收束 — 高级感定格
            "style": "品牌收官",
            "template": (
                "{product}居中构图，{scene}。"
                "{lighting}营造{color}高级氛围，{shot_size}{camera_movement}。"
                "品牌LOGO清晰可见，{quality}广告级画面。"
            ),
        },
    ]

    def build_positive(self, shot: Shot, aspect_ratio: str = "9:16",
                       extra_params: dict[str, Any] | None = None,
                       shot_index: int = 0) -> str:
        """构建正向提示词 — 每个镜头用专属话术模板.

        Args:
            shot: 镜头数据
            aspect_ratio: 画幅比例
            extra_params: 额外参数
            shot_index: 镜头序号 (0-4)，决定话术风格

        Returns:
            正向提示词字符串
        """
        tmpl = self._SHOT_TEMPLATES[shot_index % len(self._SHOT_TEMPLATES)]

        # 运镜描述
        movement = shot.camera_movement
        if movement and movement != "静态":
            movement_str = f"{movement}运镜，"
        else:
            movement_str = ""

        # 镜头描述
        camera_desc = f"{shot.shot_size}"
        if movement_str:
            camera_desc += f"，{movement_str.rstrip('，')}"

        vars_dict = {
            "product": shot.subject,
            "scene": shot.scene or "简约背景",
            "action": shot.action or f"{shot.subject}展示",
            "shot_size": shot.shot_size or "中景",
            "camera_movement": movement_str,
            "lighting": shot.lighting or "柔和光线",
            "color": shot.color_palette or "中性色调",
            "quality": "4K、电影级画质",
        }

        prompt = tmpl["template"].format(**vars_dict)

        # 清理多余标点
        prompt = re.sub(r'，，+', '，', prompt)
        prompt = re.sub(r'。，', '。', prompt)
        prompt = re.sub(r'，。', '。', prompt)
        prompt = re.sub(r' ，', ' ', prompt)
        prompt = re.sub(r'， $', '', prompt)
        prompt = re.sub(r' {2,}', ' ', prompt)

        if not prompt.endswith("。"):
            prompt += "。"

        return prompt

    def build_negative(self, shot: Shot, extra_negatives: list[str] | None = None) -> str:
        """构建负面提示词."""
        negatives = self.DEFAULT_NEGATIVE.copy()

        if extra_negatives:
            negatives.extend(extra_negatives)

        movement = shot.camera_movement
        if movement in ("横移", "推进", "拉远", "环绕"):
            negatives.extend(["运动轨迹突变", "速度不均匀", "画面跳跃"])
        if movement == "环绕":
            negatives.append("物体位置偏移")

        seen: set[str] = set()
        unique: list[str] = []
        for n in negatives:
            if n.lower() not in seen:
                seen.add(n.lower())
                unique.append(n)

        return "，".join(unique)

    def build_all(self, shot: Shot, aspect_ratio: str = "9:16",
                  extra_params: dict[str, Any] | None = None,
                  extra_negatives: list[str] | None = None,
                  shot_index: int = 0) -> tuple[str, str]:
        """同时构建正负提示词."""
        positive = self.build_positive(shot, aspect_ratio, extra_params, shot_index=shot_index)
        negative = self.build_negative(shot, extra_negatives)
        return positive, negative


class KlingPromptBuilder(BasePromptBuilder):
    """可灵（Kling）提示词构建器."""

    PROVIDER = "kling"

    def __init__(self, model_name: str = "", model_version: str = "") -> None:
        super().__init__()
        self.model_name = model_name
        self.model_version = model_version

    def build_positive(self, shot: Shot, aspect_ratio: str = "9:16",
                       extra_params: dict[str, Any] | None = None,
                       shot_index: int = 0) -> str:
        prompt = super().build_positive(shot, aspect_ratio, extra_params, shot_index=shot_index)
        if not prompt.endswith("。"):
            prompt += "。"
        return prompt


class JimengPromptBuilder(BasePromptBuilder):
    """即梦（Jimeng）提示词构建器."""

    PROVIDER = "jimeng"

    def __init__(self, model_name: str = "", model_version: str = "") -> None:
        super().__init__()
        self.model_name = model_name
        self.model_version = model_version

    def build_positive(self, shot: Shot, aspect_ratio: str = "9:16",
                       extra_params: dict[str, Any] | None = None,
                       shot_index: int = 0) -> str:
        prompt = super().build_positive(shot, aspect_ratio, extra_params, shot_index=shot_index)
        if not prompt.endswith("。"):
            prompt += "。"
        return prompt


# ---------------------------------------------------------------------------
# LLM 驱动的提示词生成器（可选增强）
# ---------------------------------------------------------------------------

class LLMPromptBuilder:
    """基于 LLM 的提示词生成器 — 可选增强，LLM 不可用时自动回退."""

    PROVIDER = "llm"

    def __init__(self, mock: bool = False) -> None:
        self._fallback_kling = KlingPromptBuilder()
        self._fallback_jimeng = JimengPromptBuilder()
        self._mock = mock

    def _get_llm(self):
        from .llm import get_llm_client
        return get_llm_client()

    def build_all(self, shot: Any, shot_index: int,
                  product_name: str, selling_points: list[str],
                  brand_keywords: list[str], aspect_ratio: str = "9:16",
                  provider: str = "kling",
                  extra_negatives: list[str] | None = None) -> tuple[str, str]:
        """生成正负提示词 — 尝试 LLM，失败回退模板."""
        # 直接用模板（快速、稳定、有变化）
        if provider == "jimeng":
            return self._fallback_jimeng.build_all(
                shot, aspect_ratio, shot_index=shot_index, extra_negatives=extra_negatives)
        return self._fallback_kling.build_all(
            shot, aspect_ratio, shot_index=shot_index, extra_negatives=extra_negatives)
