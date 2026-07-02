"""推荐模块.

对比实验变量，计算推荐分数并输出推荐方案。
"""

from __future__ import annotations

import logging
from typing import Any

from .config import ConfigLoader
from .models import Experiment, VariantResult

logger = logging.getLogger(__name__)


class Recommender:
    """推荐引擎.

    基于多维度评分和可配置权重，对实验变量进行排序和推荐。
    """

    def __init__(self) -> None:
        cfg = ConfigLoader.get_recommendation_weights()
        self._weights: dict[str, float] = cfg.get("weights", {
            "brand_consistency": 0.20,
            "product_fidelity": 0.25,
            "motion_naturalness": 0.20,
            "selling_point_clarity": 0.20,
            "promotion_safety": 0.15,
        })
        self._cost_penalty: float = cfg.get("cost_penalty", 0.05)
        self._failure_penalty: float = cfg.get("failure_penalty", 0.10)
        self._tie_threshold: float = cfg.get("tie_threshold", 3.0)

    def recommend(
        self,
        experiment: Experiment,
        variant_results: list[VariantResult],
    ) -> dict[str, Any]:
        """生成推荐.

        Args:
            experiment: 实验定义
            variant_results: 变量结果列表

        Returns:
            {
                "recommended": str (variant name),
                "reasoning": str,
                "is_tie": bool,
                "rankings": list[dict],
                "scores": dict,
            }
        """
        if not variant_results:
            return {
                "recommended": "",
                "reasoning": "无可用变量结果",
                "is_tie": False,
                "rankings": [],
                "scores": {},
            }

        # 计算每个 variant 的综合推荐分
        scored: list[dict[str, Any]] = []
        for vr in variant_results:
            score = self._compute_score(vr)
            scored.append({
                "variant_name": vr.variant_name,
                "total_score": vr.total_score,
                "recommendation_score": score["total"],
                "breakdown": score["breakdown"],
                "evaluation": vr.evaluation,
            })

        # 排序
        scored.sort(key=lambda x: x["recommendation_score"], reverse=True)

        # 检查是否接近（tie）
        is_tie = False
        if len(scored) >= 2:
            diff = scored[0]["recommendation_score"] - scored[1]["recommendation_score"]
            if abs(diff) < self._tie_threshold:
                is_tie = True

        # 构建推荐
        best = scored[0]
        if is_tie:
            reasoning = (
                f"变量 '{scored[0]['variant_name']}' 和 '{scored[1]['variant_name']}' "
                f"分数接近（差距 {scored[0]['recommendation_score'] - scored[1]['recommendation_score']:.1f} "
                f"< 阈值 {self._tie_threshold}），无显著优势，建议人工复核。"
            )
        else:
            reasoning = (
                f"推荐变量 '{best['variant_name']}'，"
                f"综合得分 {best['recommendation_score']:.1f}。"
            )
            # 列出优势维度
            strengths = []
            eval_scores = {
                "品牌一致性": best["evaluation"].brand_consistency.score,
                "产品还原度": best["evaluation"].product_fidelity.score,
                "运动自然度": best["evaluation"].motion_naturalness.score,
                "卖点清晰度": best["evaluation"].selling_point_clarity.score,
                "宣传安全性": best["evaluation"].promotion_safety.score,
            }
            for dim, s in sorted(eval_scores.items(), key=lambda x: x[1], reverse=True)[:2]:
                strengths.append(f"{dim}({s:.0f})")
            reasoning += f" 优势维度: {', '.join(strengths)}。"

        # 每个 variant 的优缺点
        for item in scored:
            pros, cons = self._analyze_pros_cons(item["evaluation"])
            item["pros"] = pros
            item["cons"] = cons

        return {
            "recommended": best["variant_name"],
            "recommendation_score": best["recommendation_score"],
            "reasoning": reasoning,
            "is_tie": is_tie,
            "rankings": [
                {
                    "rank": i + 1,
                    "variant_name": s["variant_name"],
                    "score": s["recommendation_score"],
                    "pros": s.get("pros", []),
                    "cons": s.get("cons", []),
                }
                for i, s in enumerate(scored)
            ],
            "scores": {
                s["variant_name"]: s["recommendation_score"] for s in scored
            },
        }

    def _compute_score(self, vr: VariantResult) -> dict[str, Any]:
        """计算推荐分.

        recommendation_score =
            0.20 * brand_consistency +
            0.25 * product_fidelity +
            0.20 * motion_naturalness +
            0.20 * selling_point_clarity +
            0.15 * promotion_safety -
            cost_penalty -
            failure_penalty
        """
        e = vr.evaluation

        breakdown = {
            "brand_consistency": self._weights["brand_consistency"] * e.brand_consistency.score,
            "product_fidelity": self._weights["product_fidelity"] * e.product_fidelity.score,
            "motion_naturalness": self._weights["motion_naturalness"] * e.motion_naturalness.score,
            "selling_point_clarity": self._weights["selling_point_clarity"] * e.selling_point_clarity.score,
            "promotion_safety": self._weights["promotion_safety"] * e.promotion_safety.score,
        }

        total = sum(breakdown.values())

        # 惩罚项
        failed = sum(
            1 for r in vr.generation_records
            if r.generation_status.value in ("failed",)
        )
        if failed > 0:
            total -= self._failure_penalty * failed
            breakdown["failure_penalty"] = -self._failure_penalty * failed

        return {
            "total": round(total, 2),
            "breakdown": breakdown,
        }

    def _analyze_pros_cons(self, evaluation: Any) -> tuple[list[str], list[str]]:
        """分析维度优劣势."""
        pros: list[str] = []
        cons: list[str] = []

        dims = [
            ("品牌一致性", evaluation.brand_consistency),
            ("产品还原度", evaluation.product_fidelity),
            ("运动自然度", evaluation.motion_naturalness),
            ("卖点清晰度", evaluation.selling_point_clarity),
            ("宣传安全性", evaluation.promotion_safety),
        ]

        for name, criterion in dims:
            score = criterion.score
            if score >= 80:
                pros.append(f"{name}: {score:.0f}分")
            elif score < 60:
                cons.append(f"{name}: {score:.0f}分")
                if criterion.suggestions:
                    cons.append(f"  → {criterion.suggestions[0]}")

        return pros, cons


def validate_weights(weights: dict[str, float]) -> None:
    """验证权重总和为 1.0.

    Args:
        weights: 权重字典

    Raises:
        ValueError: 如果权重总和不接近 1.0
    """
    total = sum(weights.values())
    if abs(total - 1.0) > 0.01:
        raise ValueError(
            f"权重总和应为 1.0，当前为 {total}。"
            f"请检查配置中的 evaluation.weights 或 recommendation.weights。"
        )
