"""Seedream 图片生成模块 — 火山方舟 Ark API.

为分镜镜头生成参考图，支持 Seedream 4.0/4.5/5.0 Lite。
"""

from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .config import get_env

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# API 调用
# ---------------------------------------------------------------------------

_SEEDREAM_ENDPOINT = "/images/generations"


def _generate_image(
    prompt: str,
    model: str = "",
    api_key: str = "",
    api_base: str = "",
    size: str = "1080x1920",
    response_format: str = "b64_json",
    watermark: bool = False,
    timeout: int = 120,
) -> dict[str, Any]:
    """调用 Seedream API 生成图片.

    Args:
        prompt: 提示词（中文，建议 ≤300 字）
        model: 模型 endpoint ID
        api_key: API key
        api_base: API base URL
        size: 图片尺寸，如 "1080x1920", "2K", "4K"
        response_format: "url" 或 "b64_json"
        watermark: 是否加水印
        timeout: 超时秒数

    Returns:
        {"success": bool, "image_b64": str, "image_url": str, "error": str}
    """
    key = api_key or get_env("LLM_API_KEY")
    base = api_base or get_env("LLM_API_BASE", "https://ark.cn-beijing.volces.com/api/v3")
    model_name = model or get_env("SEEDREAM_MODEL", "")

    if not key:
        return {"success": False, "image_b64": "", "image_url": "", "error": "未配置 API Key"}
    if not model_name:
        return {"success": False, "image_b64": "", "image_url": "", "error": "未配置 Seedream 模型"}

    url = base.rstrip("/") + _SEEDREAM_ENDPOINT

    payload_dict: dict[str, Any] = {
        "model": model_name,
        "prompt": prompt,
        "response_format": response_format,
        "watermark": watermark,
    }
    if size:
        payload_dict["size"] = size
    payload = json.dumps(payload_dict).encode("utf-8")

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    }

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if "data" not in data or not data["data"]:
                return {"success": False, "image_b64": "", "image_url": "",
                        "error": f"API 返回无数据: {json.dumps(data, ensure_ascii=False)[:300]}"}

            img = data["data"][0]
            return {
                "success": True,
                "image_b64": img.get("b64_json", ""),
                "image_url": img.get("url", ""),
                "error": "",
                "size": img.get("size", ""),
                "usage": data.get("usage", {}),
            }
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        logger.error("Seedream HTTP %s: %s", e.code, body[:500])
        return {"success": False, "image_b64": "", "image_url": "",
                "error": f"HTTP {e.code}: {body[:300]}"}
    except Exception as e:
        logger.error("Seedream 请求异常: %s", e)
        return {"success": False, "image_b64": "", "image_url": "", "error": str(e)}


# ---------------------------------------------------------------------------
# 图片生成客户端
# ---------------------------------------------------------------------------

class ImageGenerator:
    """Seedream 图片生成客户端.

    支持：
    - 单图生成
    - 批量生成（分镜参考图）
    - 自动保存
    - Mock 模式测试
    """

    def __init__(
        self,
        model: str = "",
        api_key: str = "",
        api_base: str = "",
        mock: bool = False,
    ) -> None:
        self.model = model or get_env("SEEDREAM_MODEL", "")
        self.api_key = api_key or get_env("SEEDREAM_API_KEY") or get_env("LLM_API_KEY")
        self.api_base = api_base or get_env("SEEDREAM_API_BASE") or get_env("LLM_API_BASE", "https://ark.cn-beijing.volces.com/api/v3")
        self.mock = mock

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.model)

    def generate(
        self,
        prompt: str,
        size: str = "",
        save_to: Optional[Path] = None,
    ) -> dict[str, Any]:
        """生成单张图片.

        Args:
            prompt: 图片提示词
            size: 尺寸
            save_to: 保存路径（可选）

        Returns:
            {"success": bool, "path": str, "image_b64": str, "error": str}
        """
        if self.mock:
            return self._mock_generate(prompt, save_to)

        if not self.is_configured:
            return {"success": False, "path": "", "image_b64": "",
                    "error": "Seedream 未配置，请设置 SEEDREAM_MODEL 环境变量"}

        result = _generate_image(
            prompt=prompt,
            model=self.model,
            api_key=self.api_key,
            api_base=self.api_base,
            size=size,
        )

        if result["success"] and result["image_b64"] and save_to:
            save_to = Path(save_to)
            save_to.parent.mkdir(parents=True, exist_ok=True)
            with open(save_to, "wb") as f:
                f.write(base64.b64decode(result["image_b64"]))
            result["path"] = str(save_to)

        return {
            "success": result["success"],
            "path": str(save_to) if save_to else "",
            "image_b64": result["image_b64"],
            "error": result["error"],
        }

    def generate_shot_references(
        self,
        shots: list[Any],  # list[Shot]
        project_id: str,
        output_dir: Path,
        aspect_ratio: str = "9:16",
    ) -> list[dict[str, Any]]:
        """为分镜中的每个镜头生成参考图.

        Args:
            shots: Shot 对象列表
            project_id: 项目ID
            output_dir: 输出目录
            aspect_ratio: 画幅比例

        Returns:
            [{"shot_id": str, "success": bool, "path": str, "error": str}, ...]
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # 确定尺寸
        size = self._aspect_to_size(aspect_ratio)
        results: list[dict[str, Any]] = []

        for i, shot in enumerate(shots):
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            filename = f"{project_id}_{shot.shot_id}_ref_{ts}.png"
            save_to = output_dir / filename

            # 构建图片提示词（精简版，适合图片生成）
            img_prompt = self._shot_to_image_prompt(shot, aspect_ratio)

            logger.info("生成参考图 %d/%d: %s", i + 1, len(shots), shot.shot_id)
            result = self.generate(prompt=img_prompt, size=size, save_to=save_to)

            results.append({
                "shot_id": shot.shot_id,
                "success": result["success"],
                "path": result["path"],
                "prompt": img_prompt,
                "error": result["error"],
            })

            # 避免请求过快
            if not self.mock and i < len(shots) - 1:
                time.sleep(1)

        return results

    @staticmethod
    def _shot_to_image_prompt(shot: Any, aspect_ratio: str) -> str:
        """将 Shot 对象转为图片生成提示词.

        针对 Seedream 优化：简洁描述 + 风格关键词。
        """
        parts = [shot.subject]
        if shot.scene:
            parts.append(shot.scene)
        if shot.action:
            parts.append(shot.action)

        style_parts = []
        if shot.lighting:
            style_parts.append(shot.lighting)
        if shot.color_palette:
            style_parts.append(shot.color_palette)
        if shot.shot_size:
            style_parts.append(f"{shot.shot_size}景别")
        if shot.composition:
            style_parts.append(shot.composition)

        prompt = "，".join(parts)
        if style_parts:
            prompt += "，" + "，".join(style_parts)
        prompt += "，产品摄影，广告级画质，高级感，竖屏" if aspect_ratio == "9:16" else "，产品摄影，广告级画质"

        # 限制长度
        if len(prompt) > 300:
            prompt = prompt[:297] + "..."

        return prompt

    @staticmethod
    def _aspect_to_size(aspect_ratio: str) -> str:
        """画幅比例转 Seedream 尺寸."""
        return "2K"  # Seedream 4.5 用语义尺寸最稳定

    def _mock_generate(self, prompt: str, save_to: Optional[Path] = None) -> dict[str, Any]:
        """Mock 模式：生成占位图片."""
        from PIL import Image, ImageDraw, ImageFont

        # 解析尺寸
        width, height = 1080, 1920
        img = Image.new("RGB", (width, height), color=(30, 30, 40))

        draw = ImageDraw.Draw(img)
        # 简单绘制
        draw.rectangle([50, 50, width - 50, height - 50], outline=(100, 100, 120), width=3)
        draw.text(
            (width // 2 - 200, height // 2 - 50),
            f"[Seedream Mock]\n{prompt[:80]}...",
            fill=(200, 200, 220),
        )

        if save_to:
            save_to = Path(save_to)
            save_to.parent.mkdir(parents=True, exist_ok=True)
            img.save(save_to)
            return {"success": True, "path": str(save_to), "image_b64": "", "error": ""}

        return {"success": True, "path": "", "image_b64": "", "error": ""}


# ---------------------------------------------------------------------------
# 全局单例
# ---------------------------------------------------------------------------

_default_image_gen: Optional[ImageGenerator] = None


def get_image_generator(mock: bool = False) -> ImageGenerator:
    """获取全局图片生成器."""
    global _default_image_gen
    if _default_image_gen is None:
        _default_image_gen = ImageGenerator(mock=mock)
    return _default_image_gen
