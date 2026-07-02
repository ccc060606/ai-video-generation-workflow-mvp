"""分镜生成模块."""

from __future__ import annotations

import copy
from typing import Optional

from .config import ConfigLoader
from .models import ProductBrief, Shot, Storyboard


# 默认 5 镜头分配方案（15 秒）
DEFAULT_SHOT_DISTRIBUTION: list[tuple[float, float, str, str]] = [
    (0, 2, "视觉钩子", "快速吸引目标人群注意力"),
    (2, 5, "产品首次展示", "展示产品外观和品牌标识"),
    (5, 8, "核心卖点演示", "突出产品最核心的差异化卖点"),
    (8, 12, "使用场景或效果", "展示产品在实际场景中的状态"),
    (12, 15, "品牌收束和CTA", "强化品牌记忆，引导下一步行动"),
]


class StoryboardGenerator:
    """分镜生成器.

    根据 ProductBrief 生成符合时长约束和叙事结构的分镜。
    """

    def __init__(self) -> None:
        self.shot_distribution: list[tuple[float, float, str, str]] = DEFAULT_SHOT_DISTRIBUTION
        # 尝试从配置加载
        try:
            cfg = ConfigLoader.get_default()
            dist = cfg.get("storyboard", {}).get("shot_distribution", [])
            if dist and len(dist) == 5:
                self.shot_distribution = [
                    (s[0], s[1], "", "") for s in dist
                ]
        except Exception:
            pass

    def generate(self, brief: ProductBrief, shot_count: Optional[int] = None) -> Storyboard:
        """根据产品 Brief 生成分镜.

        Args:
            brief: 产品信息
            shot_count: 镜头数量（默认5，暂不支持其他值）

        Returns:
            完整的 Storyboard

        Raises:
            ValueError: 如果参数无效
        """
        if shot_count is not None and shot_count not in (1, 2, 3, 4, 5, 6, 7, 8):
            raise ValueError(f"镜头数量 {shot_count} 暂不支持，请使用 5 镜头默认方案")

        shots: list[Shot] = []
        selling_points = brief.selling_points.copy() if brief.selling_points else ["产品核心价值"]

        for idx, (start, end, goal_hint, detail_hint) in enumerate(self.shot_distribution):
            # 分配卖点（循环使用）
            sp = selling_points[idx % len(selling_points)] if selling_points else ""

            # 最后一个镜头必须包含品牌/CTA
            is_last = idx == len(self.shot_distribution) - 1

            shot = self._build_shot(
                idx=idx,
                start=start,
                end=end,
                goal_hint=goal_hint,
                detail_hint=detail_hint,
                selling_point=sp,
                brief=brief,
                is_last=is_last,
            )
            shots.append(shot)

        # 确保必选元素覆盖
        self._ensure_required_elements(shots, brief)

        storyboard = Storyboard(
            project_id=brief.project_id,
            duration_seconds=float(brief.duration_seconds),
            aspect_ratio=brief.aspect_ratio,
            shots=shots,
        )

        # 验证
        issues = storyboard.validate_completeness()
        if issues:
            raise ValueError(f"分镜验证失败:\n" + "\n".join(f"  - {i}" for i in issues))

        return storyboard

    def _build_shot(
        self,
        idx: int,
        start: float,
        end: float,
        goal_hint: str,
        detail_hint: str,
        selling_point: str,
        brief: ProductBrief,
        is_last: bool,
    ) -> Shot:
        """构建单个镜头."""
        duration = end - start

        # 根据风格和镜头位置确定参数
        visual_style = brief.visual_style
        shot_size = self._pick_shot_size(visual_style, idx)
        camera_movement = self._pick_movement(visual_style, idx)
        lighting = self._pick_lighting(visual_style)
        color = self._pick_colors(brief)

        # 文本叠加
        text_overlay = ""
        if is_last:
            text_overlay = f"{brief.product_name}\n{' '.join(brief.selling_points[:2])}"
        elif idx == 0:
            text_overlay = brief.product_name
        elif selling_point:
            text_overlay = selling_point

        # 叙事目标
        narrative_goal = goal_hint if goal_hint else detail_hint

        # CTA 检查
        if is_last:
            narrative_goal = f"品牌收束: {brief.product_name}，引导关注/点击"

        return Shot(
            start_time=start,
            end_time=end,
            duration=duration,
            narrative_goal=narrative_goal,
            selling_point=selling_point,
            subject=brief.product_name,
            scene=self._pick_scene(brief, idx),
            action=self._pick_action(brief, idx),
            shot_size=shot_size,
            camera_angle="平视",
            camera_movement=camera_movement,
            movement_direction=self._pick_direction(camera_movement),
            movement_speed="medium",
            lens_mm=self._pick_lens(shot_size),
            depth_of_field=self._pick_dof(visual_style),
            lighting=lighting,
            color_palette=color,
            composition=self._pick_composition(visual_style),
            texture="",
            rhythm="",
            transition="叠化" if idx > 0 else "淡入",
            text_overlay=text_overlay,
            voiceover="",
            sound_effect="",
            music_mood="舒缓、高级",
        )

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    @staticmethod
    def _pick_shot_size(styles: list[str], idx: int) -> str:
        if "高级感" in styles:
            return "特写" if idx in (0, 2) else "中近景"
        if "极简" in styles:
            return "中景"
        return "中景"

    @staticmethod
    def _pick_movement(styles: list[str], idx: int) -> str:
        if "动态运镜" in styles:
            movements = ["横移", "推进", "环绕", "跟随"]
            return movements[idx % len(movements)]
        return "静态"

    @staticmethod
    def _pick_direction(movement: str) -> str:
        mapping = {
            "横移": "左到右",
            "推进": "前向",
            "拉远": "后向",
            "环绕": "顺时针",
            "跟随": "前向",
        }
        return mapping.get(movement, "")

    @staticmethod
    def _pick_lighting(styles: list[str]) -> str:
        if "高级感" in styles:
            return "柔和侧逆光、轮廓光"
        if "极简" in styles:
            return "均匀柔光"
        if "温暖" in styles:
            return "暖光、金色光线"
        return "自然柔光"

    @staticmethod
    def _pick_lens(shot_size: str) -> str:
        mapping = {"特写": "85mm", "中近景": "50mm", "中景": "35mm", "全景": "24mm"}
        return mapping.get(shot_size, "50mm")

    @staticmethod
    def _pick_dof(styles: list[str]) -> str:
        if "高级感" in styles:
            return "浅景深"
        return "中等景深"

    @staticmethod
    def _pick_composition(styles: list[str]) -> str:
        if "高级感" in styles:
            return "中心构图、黄金分割、留白"
        if "极简" in styles:
            return "大量留白、对称构图"
        return "三分法构图"

    @staticmethod
    def _pick_colors(brief: ProductBrief) -> str:
        if brief.brand_colors:
            return f"以{brief.brand_colors[0]}为主色调，{'、'.join(brief.brand_colors[:3])}"
        return ""

    @staticmethod
    def _pick_scene(brief: ProductBrief, idx: int) -> str:
        if idx == 0:
            return "纯净背景、柔光环境"
        if idx == 1:
            return "简约展示台、品牌场景"
        if idx == 2:
            return "产品特写、微距视角"
        if idx == 3:
            return "生活场景、自然光环境"
        return "品牌收官镜头、LOGO 展示"

    @staticmethod
    def _pick_action(brief: ProductBrief, idx: int) -> str:
        product = brief.product_name
        if idx == 0:
            return f"{product}优雅呈现，光线流动"
        if idx == 1:
            return f"{product}缓缓旋转展示，品牌标识清晰"
        if idx == 2:
            return f"镜头推进{product}细节，展示质地与光泽"
        if idx == 3:
            return f"{product}在实际使用场景中自然融入"
        return f"{product}与品牌名称定格，引导关注"

    @staticmethod
    def _ensure_required_elements(shots: list[Shot], brief: ProductBrief) -> None:
        """确保必选元素被覆盖."""
        if not brief.required_elements:
            return

        covered: set[str] = set()

        for shot in shots:
            text = (
                shot.subject
                + shot.scene
                + shot.action
                + shot.text_overlay
                + shot.narrative_goal
                + shot.positive_prompt
            )
            for elem in brief.required_elements:
                if elem in text:
                    covered.add(elem)

        missing = set(brief.required_elements) - covered
        if missing:
            # 将缺失元素追加到最后一个镜头
            last = shots[-1]
            last.text_overlay += "\n" + "、".join(missing)
            last.narrative_goal += f" | 包含: {', '.join(missing)}"
