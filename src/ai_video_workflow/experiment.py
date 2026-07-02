"""实验对比管理."""

from __future__ import annotations

import copy
import logging
from pathlib import Path
from typing import Any

import yaml

from .config import ConfigLoader
from .evaluator import VideoEvaluator
from .models import (
    EvaluationMode,
    Experiment,
    ExperimentResult,
    GenerationRecord,
    GenerationStatus,
    ProductBrief,
    Storyboard,
    VariantConfig,
    VariantResult,
)
from .providers.manual import ManualProvider
from .providers.mock import MockProvider
from .storyboard import StoryboardGenerator

logger = logging.getLogger(__name__)


class ExperimentRunner:
    """实验执行器.

    管理一个实验的完整生命周期：
    1. 根据 Variant 修改提示词和参数
    2. 生成/模拟视频
    3. 执行评估
    4. 汇总结果
    """

    def __init__(self, use_mock: bool = True) -> None:
        self.use_mock = use_mock
        self.storyboard_gen = StoryboardGenerator()
        self.evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
        if use_mock:
            self.provider = MockProvider()
        else:
            self.provider = ManualProvider()

    def run(self, experiment: Experiment) -> ExperimentResult:
        """执行实验.

        Args:
            experiment: 实验定义

        Returns:
            ExperimentResult
        """
        variant_results: list[VariantResult] = []

        for variant in experiment.variants:
            logger.info("运行变量: %s", variant.name)
            try:
                vr = self._run_variant(experiment.brief, variant, experiment.evaluation_weights)
                variant_results.append(vr)
            except Exception as e:
                logger.error("变量 %s 执行失败: %s", variant.name, e)
                # 继续执行其他变量

        # 排序
        sorted_results = sorted(
            variant_results,
            key=lambda vr: vr.total_score,
            reverse=True,
        )

        # 排名
        rankings = []
        for rank, vr in enumerate(sorted_results, 1):
            rankings.append({
                "rank": rank,
                "variant_name": vr.variant_name,
                "total_score": vr.total_score,
                "run_id": vr.run_id,
                "evaluation": {
                    "brand_consistency": vr.evaluation.brand_consistency.score,
                    "product_fidelity": vr.evaluation.product_fidelity.score,
                    "motion_naturalness": vr.evaluation.motion_naturalness.score,
                    "selling_point_clarity": vr.evaluation.selling_point_clarity.score,
                    "promotion_safety": vr.evaluation.promotion_safety.score,
                },
            })

        # 推荐
        from .recommender import Recommender
        rec = Recommender()
        recommendation = rec.recommend(experiment, variant_results)

        return ExperimentResult(
            experiment_id=experiment.experiment_id,
            project_id=experiment.project_id,
            variant_results=variant_results,
            rankings=rankings,
            recommendation=recommendation,
        )

    def _run_variant(
        self,
        brief: ProductBrief,
        variant: VariantConfig,
        weights: dict[str, float],
    ) -> VariantResult:
        """运行单个实验变量."""
        # 复制 brief 并应用覆盖
        modified_brief = copy.deepcopy(brief)

        # 生成分镜
        storyboard = self.storyboard_gen.generate(modified_brief)

        # 应用 variant 覆盖到镜头
        for shot in storyboard.shots:
            if variant.camera_movement:
                shot.camera_movement = variant.camera_movement
            if variant.movement_speed:
                shot.movement_speed = variant.movement_speed
            if variant.shot_size:
                shot.shot_size = variant.shot_size

            # 提示词覆盖
            if variant.prompt_overrides:
                for key, val in variant.prompt_overrides.items():
                    shot.positive_prompt += f"，{val}"

            if variant.negative_prompt_overrides:
                for key, val in variant.negative_prompt_overrides.items():
                    shot.negative_prompt += f"，{val}"

        # 生成模拟记录
        records: list[GenerationRecord] = []
        for shot in storyboard.shots:
            task = self.provider.export_task(
                shot, brief.project_id, brief.aspect_ratio,
                model_name=variant.model_name or self.provider.name,
            )
            record = self.provider.submit_task(task)
            records.append(record)

        # 评估
        eval_result = self.evaluator.evaluate(storyboard, brief)

        # 构建结果
        vr = VariantResult(
            variant_name=variant.name,
            run_id=records[0].run_id if records else "",
            evaluation=eval_result,
            generation_records=records,
        )
        vr.compute_score(weights)
        return vr


def load_experiment(path: Path) -> Experiment:
    """从 YAML 文件加载实验定义.

    Args:
        path: YAML 文件路径

    Returns:
        Experiment 对象
    """
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if not data:
        raise ValueError(f"实验文件为空: {path}")

    # 解析 brief
    brief_data = data.get("brief", {})
    brief = ProductBrief(**brief_data)

    # 解析 variants
    variants: list[VariantConfig] = []
    for v_data in data.get("variants", []):
        variants.append(VariantConfig(**v_data))

    return Experiment(
        experiment_id=data.get("experiment_id", ""),
        project_id=data.get("project_id", brief.project_id),
        description=data.get("description", ""),
        brief=brief,
        variants=variants,
        evaluation_weights=data.get("evaluation_weights", {
            "brand_consistency": 0.20,
            "product_fidelity": 0.25,
            "motion_naturalness": 0.20,
            "selling_point_clarity": 0.20,
            "promotion_safety": 0.15,
        }),
    )
