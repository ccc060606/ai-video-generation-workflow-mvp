"""抽象风格参数化模块.

将"高级感、动态运镜"等抽象描述拆解为可执行的结构化参数。
所有映射关系通过 YAML 配置文件驱动，可扩展。
"""

from __future__ import annotations

import logging
from typing import Any

from .config import ConfigLoader

logger = logging.getLogger(__name__)


class StyleParameterParser:
    """风格参数解析器.

    从 YAML 配置读取风格关键词映射，将抽象风格描述
    转换为结构化的拍摄和视觉参数。
    """

    def __init__(self) -> None:
        self._mappings: dict[str, dict[str, Any]] = {}
        self._load_mappings()

    def _load_mappings(self) -> None:
        """从 YAML 加载风格映射."""
        try:
            self._mappings = ConfigLoader.get_style_mappings()
        except Exception as e:
            logger.warning("加载风格映射失败: %s，使用空映射", e)
            self._mappings = {}

    def add_style(self, name: str, parameters: dict[str, Any]) -> None:
        """动态添加风格映射（无需修改 YAML）.

        Args:
            name: 风格名称
            parameters: 参数字典
        """
        self._mappings[name] = parameters

    def parse(self, styles: list[str]) -> dict[str, Any]:
        """解析一组风格关键词，合并为统一的参数集.

        Args:
            styles: 风格关键词列表，如 ["高级感", "极简", "动态运镜"]

        Returns:
            合并后的参数字典。相同键后面的风格会覆盖前面的。

        Raises:
            不会因未知风格词抛出异常，只记录警告。
        """
        result: dict[str, Any] = {}

        for style in styles:
            if style in self._mappings:
                mapping = self._mappings[style]
                result.update(mapping)
            else:
                logger.warning("未知风格关键词 '%s'，已忽略（可在 configs/style_mappings.yaml 中添加）", style)

        return result

    def parse_to_shot_params(self, styles: list[str]) -> dict[str, Any]:
        """将风格参数扁平化为可直接填入 Shot 的字段.

        Args:
            styles: 风格关键词列表

        Returns:
            适合 Shot 构造的扁平参数字典
        """
        raw = self.parse(styles)
        shot_params: dict[str, Any] = {}

        # 映射到 Shot 字段
        if "shot_sizes" in raw:
            shot_params["shot_size"] = raw["shot_sizes"][0] if raw["shot_sizes"] else ""
        if "lens_mm" in raw:
            shot_params["lens_mm"] = str(raw["lens_mm"][0]) if isinstance(raw["lens_mm"], list) else str(raw["lens_mm"])
        if "lighting" in raw:
            shot_params["lighting"] = raw["lighting"]
        if "depth_of_field" in raw:
            shot_params["depth_of_field"] = raw["depth_of_field"]
        if "composition" in raw:
            shot_params["composition"] = raw["composition"]
        if "color_palette" in raw:
            shot_params["color_palette"] = raw["color_palette"]
        if "texture" in raw:
            shot_params["texture"] = raw["texture"]
        if "rhythm" in raw:
            shot_params["rhythm"] = raw["rhythm"]

        # 运镜
        if "movement_types" in raw:
            shot_params["camera_movement"] = raw["movement_types"][0] if raw["movement_types"] else ""
        if "direction" in raw:
            shot_params["movement_direction"] = raw["direction"]
        if "speed" in raw:
            shot_params["movement_speed"] = raw["speed"]
        if "speed_value" in raw:
            shot_params["movement_speed"] = str(raw["speed_value"])

        return shot_params

    def list_known_styles(self) -> list[str]:
        """列出所有已知风格关键词."""
        return sorted(self._mappings.keys())

    def get_style_detail(self, style_name: str) -> dict[str, Any] | None:
        """获取单个风格的详细参数."""
        return self._mappings.get(style_name)

    def reload(self) -> None:
        """重新加载 YAML 配置."""
        ConfigLoader.clear_cache()
        self._load_mappings()
