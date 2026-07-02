"""配置加载与管理."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from .models import PlatformInfo, PlatformResolution


# ---------------------------------------------------------------------------
# 路径工具
# ---------------------------------------------------------------------------

def get_project_root() -> Path:
    """返回项目根目录（ai_video_workflow/）."""
    return Path(__file__).resolve().parent.parent.parent


def get_config_dir() -> Path:
    """返回配置目录."""
    return get_project_root() / "configs"


# ---------------------------------------------------------------------------
# 配置加载
# ---------------------------------------------------------------------------

class ConfigLoader:
    """YAML 配置加载器，支持缓存."""

    _cache: dict[str, dict[str, Any]] = {}

    @classmethod
    def load(cls, name: str) -> dict[str, Any]:
        """加载配置文件（不含 .yaml 后缀）."""
        if name in cls._cache:
            return cls._cache[name]

        config_path = get_config_dir() / f"{name}.yaml"
        if not config_path.exists():
            raise FileNotFoundError(f"配置文件不存在: {config_path}")

        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        if data is None:
            data = {}

        cls._cache[name] = data
        return data

    @classmethod
    def clear_cache(cls) -> None:
        """清除缓存（测试用）."""
        cls._cache.clear()

    # ------------------------------------------------------------------
    # 便捷访问
    # ------------------------------------------------------------------

    @classmethod
    def get_default(cls) -> dict[str, Any]:
        return cls.load("default")

    @classmethod
    def get_platforms(cls) -> dict[str, PlatformInfo]:
        """加载平台配置并转换为 PlatformInfo 对象."""
        data = cls.load("platforms")
        platforms: dict[str, PlatformInfo] = {}
        for key, cfg in data.get("platforms", {}).items():
            resolutions: dict[str, PlatformResolution] = {}
            raw_resolutions = cfg.get("resolutions", {})
            if raw_resolutions:
                for ar, res in raw_resolutions.items():
                    resolutions[ar] = PlatformResolution(**res)

            aspect_ratios = cfg.get("aspect_ratios", [])
            if not aspect_ratios and "aspect_ratio" in cfg:
                aspect_ratios = [cfg["aspect_ratio"]]

            platforms[key] = PlatformInfo(
                key=key,
                name=cfg.get("name", key),
                aspect_ratios=aspect_ratios,
                resolutions=resolutions,
                max_duration=cfg.get("max_duration"),
                supported_formats=cfg.get("supported_formats", ["mp4"]),
                notes=cfg.get("notes", ""),
            )
        return platforms

    @classmethod
    def get_platform(cls, platform_key: str) -> PlatformInfo:
        """获取单个平台配置."""
        platforms = cls.get_platforms()
        if platform_key not in platforms:
            available = list(platforms.keys())
            raise ValueError(f"未知平台 '{platform_key}'，可用: {available}")
        return platforms[platform_key]

    @classmethod
    def get_providers(cls) -> dict[str, Any]:
        data = cls.load("providers")
        return data.get("providers", {})

    @classmethod
    def get_provider(cls, provider_key: str) -> dict[str, Any]:
        providers = cls.get_providers()
        if provider_key not in providers:
            available = list(providers.keys())
            raise ValueError(f"未知 Provider '{provider_key}'，可用: {available}")
        return providers[provider_key]

    @classmethod
    def get_risk_rules(cls) -> dict[str, Any]:
        return cls.load("risk_rules")

    @classmethod
    def get_style_mappings(cls) -> dict[str, Any]:
        data = cls.load("style_mappings")
        return data.get("styles", {})

    @classmethod
    def get_evaluation_weights(cls) -> dict[str, float]:
        data = cls.get_default()
        weights = data.get("evaluation", {}).get("weights", {})
        # 归一化
        total = sum(weights.values())
        if total > 0:
            return {k: float(v) / float(total) for k, v in weights.items()}
        return {
            "brand_consistency": 0.20,
            "product_fidelity": 0.25,
            "motion_naturalness": 0.20,
            "selling_point_clarity": 0.20,
            "promotion_safety": 0.15,
        }

    @classmethod
    def get_recommendation_weights(cls) -> dict[str, Any]:
        data = cls.get_default()
        return data.get("recommendation", {})

    @classmethod
    def get_media_settings(cls) -> dict[str, Any]:
        data = cls.get_default()
        return data.get("media", {})

    @classmethod
    def get_output_dirs(cls) -> dict[str, str]:
        data = cls.get_default()
        return data.get("output", {}).get("dirs", {})


# ---------------------------------------------------------------------------
# 环境变量
# ---------------------------------------------------------------------------

def get_env(key: str, default: str = "") -> str:
    """读取环境变量，优先 .env 文件."""
    # 尝试从 .env 文件加载
    env_file = get_project_root() / ".env"
    if env_file.exists():
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    if k.strip() == key:
                        return v.strip().strip('"').strip("'")
    return os.environ.get(key, default)
