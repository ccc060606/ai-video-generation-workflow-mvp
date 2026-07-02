"""推荐模块测试."""

import pytest

from ai_video_workflow.models import (
    EvaluationCriterion,
    EvaluationMode,
    EvaluationResult,
    Experiment,
    ProductBrief,
    VariantConfig,
    VariantResult,
)
from ai_video_workflow.recommender import Recommender, validate_weights


@pytest.fixture
def sample_brief() -> ProductBrief:
    return ProductBrief(
        project_id="test_rec",
        product_name="测试产品",
        platform="douyin",
        duration_seconds=15,
        aspect_ratio="9:16",
        selling_points=["卖点A", "卖点B"],
    )


@pytest.fixture
def sample_experiment(sample_brief) -> Experiment:
    return Experiment(
        experiment_id="test_exp",
        project_id="test_rec",
        brief=sample_brief,
        variants=[
            VariantConfig(name="方案A", provider="mock"),
            VariantConfig(name="方案B", provider="mock"),
            VariantConfig(name="方案C", provider="mock"),
        ],
    )


def make_variant_result(name: str, scores: dict[str, float]) -> VariantResult:
    """创建测试用 VariantResult."""
    eval_result = EvaluationResult(
        project_id="test_rec",
        mode=EvaluationMode.MOCK,
        brand_consistency=EvaluationCriterion(score=scores.get("brand_consistency", 80)),
        product_fidelity=EvaluationCriterion(score=scores.get("product_fidelity", 80)),
        motion_naturalness=EvaluationCriterion(score=scores.get("motion_naturalness", 80)),
        selling_point_clarity=EvaluationCriterion(score=scores.get("selling_point_clarity", 80)),
        promotion_safety=EvaluationCriterion(score=scores.get("promotion_safety", 80)),
    )
    weights = {
        "brand_consistency": 0.20,
        "product_fidelity": 0.25,
        "motion_naturalness": 0.20,
        "selling_point_clarity": 0.20,
        "promotion_safety": 0.15,
    }
    eval_result.compute_total(weights)

    vr = VariantResult(
        variant_name=name,
        run_id=f"run_{name}",
        evaluation=eval_result,
    )
    vr.compute_score(weights)
    return vr


class TestRecommender:
    def test_recommend_picks_highest(self, sample_experiment):
        vr_a = make_variant_result("方案A", {
            "brand_consistency": 90, "product_fidelity": 85,
            "motion_naturalness": 80, "selling_point_clarity": 88,
            "promotion_safety": 90,
        })
        vr_b = make_variant_result("方案B", {
            "brand_consistency": 70, "product_fidelity": 65,
            "motion_naturalness": 60, "selling_point_clarity": 72,
            "promotion_safety": 70,
        })

        rec = Recommender()
        result = rec.recommend(sample_experiment, [vr_a, vr_b])

        assert result["recommended"] == "方案A"
        assert result["rankings"][0]["variant_name"] == "方案A"

    def test_close_scores_trigger_tie(self, sample_experiment):
        vr_a = make_variant_result("方案A", {
            "brand_consistency": 82, "product_fidelity": 82,
            "motion_naturalness": 82, "selling_point_clarity": 82,
            "promotion_safety": 82,
        })
        vr_b = make_variant_result("方案B", {
            "brand_consistency": 81, "product_fidelity": 81,
            "motion_naturalness": 81, "selling_point_clarity": 81,
            "promotion_safety": 81,
        })

        rec = Recommender()
        result = rec.recommend(sample_experiment, [vr_a, vr_b])

        assert result["is_tie"], "分数接近应触发人工复核"
        assert "人工复核" in result["reasoning"]

    def test_ranking_order_correct(self, sample_experiment):
        vr_a = make_variant_result("方案A", {
            "brand_consistency": 60, "product_fidelity": 60,
            "motion_naturalness": 60, "selling_point_clarity": 60,
            "promotion_safety": 60,
        })
        vr_b = make_variant_result("方案B", {
            "brand_consistency": 90, "product_fidelity": 90,
            "motion_naturalness": 90, "selling_point_clarity": 90,
            "promotion_safety": 90,
        })
        vr_c = make_variant_result("方案C", {
            "brand_consistency": 75, "product_fidelity": 75,
            "motion_naturalness": 75, "selling_point_clarity": 75,
            "promotion_safety": 75,
        })

        rec = Recommender()
        result = rec.recommend(sample_experiment, [vr_a, vr_b, vr_c])

        assert result["rankings"][0]["variant_name"] == "方案B"
        assert result["rankings"][1]["variant_name"] == "方案C"
        assert result["rankings"][2]["variant_name"] == "方案A"

    def test_empty_results_handled(self, sample_experiment):
        rec = Recommender()
        result = rec.recommend(sample_experiment, [])
        assert result["recommended"] == ""

    def test_pros_and_cons_generated(self, sample_experiment):
        vr = make_variant_result("方案A", {
            "brand_consistency": 85, "product_fidelity": 55,
            "motion_naturalness": 80, "selling_point_clarity": 45,
            "promotion_safety": 90,
        })
        rec = Recommender()
        result = rec.recommend(sample_experiment, [vr])
        rankings = result["rankings"]
        assert len(rankings) == 1
        # 应有优劣分析
        assert "pros" in rankings[0]
        assert "cons" in rankings[0]


class TestValidateWeights:
    def test_valid_weights_pass(self):
        validate_weights({
            "brand_consistency": 0.20,
            "product_fidelity": 0.25,
            "motion_naturalness": 0.20,
            "selling_point_clarity": 0.20,
            "promotion_safety": 0.15,
        })

    def test_invalid_weights_raise(self):
        with pytest.raises(ValueError):
            validate_weights({
                "brand_consistency": 0.5,
                "product_fidelity": 0.3,
            })
