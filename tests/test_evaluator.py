"""评估模块测试."""

import pytest

from ai_video_workflow.evaluator import VideoEvaluator
from ai_video_workflow.models import (
    EvaluationCriterion,
    EvaluationMode,
    EvaluationResult,
    ProductBrief,
)
from ai_video_workflow.storyboard import StoryboardGenerator


@pytest.fixture
def sample_brief() -> ProductBrief:
    return ProductBrief(
        project_id="test_eval",
        product_name="测试精华",
        category="护肤品",
        product_description="透明玻璃瓶，银色盖子，淡金色液体",
        target_audience=["测试用户"],
        selling_points=["轻盈吸收", "水润光泽", "夜间修护"],
        platform="douyin",
        duration_seconds=15,
        aspect_ratio="9:16",
        visual_style=["高级感"],
        brand_keywords=["科技护肤", "水润"],
        brand_colors=["#E9E2D2"],
        required_elements=["产品瓶身", "品牌名称"],
        forbidden_elements=["医疗场景"],
        required_disclaimer=["实际体验因人而异"],
        risk_keywords=["根治", "永久"],
    )


class TestVideoEvaluator:
    def test_rule_based_returns_valid_result(self, sample_brief):
        gen = StoryboardGenerator()
        sb = gen.generate(sample_brief)

        evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
        result = evaluator.evaluate(sb, sample_brief)

        assert isinstance(result, EvaluationResult)
        assert 0 <= result.total_score <= 100

    def test_all_dimensions_scored(self, sample_brief):
        gen = StoryboardGenerator()
        sb = gen.generate(sample_brief)

        evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
        result = evaluator.evaluate(sb, sample_brief)

        assert result.brand_consistency.score >= 0
        assert result.product_fidelity.score >= 0
        assert result.motion_naturalness.score >= 0
        assert result.selling_point_clarity.score >= 0
        assert result.promotion_safety.score >= 0

    def test_mock_mode_returns_fixed_scores(self, sample_brief):
        gen = StoryboardGenerator()
        sb = gen.generate(sample_brief)

        evaluator = VideoEvaluator(mode=EvaluationMode.MOCK)
        result = evaluator.evaluate(sb, sample_brief)

        assert result.brand_consistency.score == 85.0
        assert result.product_fidelity.score == 80.0
        assert result.motion_naturalness.score == 78.0
        assert result.selling_point_clarity.score == 82.0
        assert result.promotion_safety.score == 90.0

    def test_manual_mode_accepts_scores(self, sample_brief):
        gen = StoryboardGenerator()
        sb = gen.generate(sample_brief)

        evaluator = VideoEvaluator(mode=EvaluationMode.MANUAL)
        result = evaluator.evaluate(
            sb, sample_brief,
            manual_scores={
                "brand_consistency": 90,
                "product_fidelity": 85,
                "motion_naturalness": 80,
                "selling_point_clarity": 88,
                "promotion_safety": 95,
            },
        )
        assert result.brand_consistency.score == 90
        assert result.total_score > 0

    def test_risk_keywords_detected(self, sample_brief):
        gen = StoryboardGenerator()
        sb = gen.generate(sample_brief)
        # 注入风险词
        sb.shots[0].positive_prompt += " 根治永久有效"

        evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
        result = evaluator.evaluate(sb, sample_brief)

        assert result.promotion_safety.score < 85  # 应该降低

    def test_evaluation_computes_total_correctly(self, sample_brief):
        gen = StoryboardGenerator()
        sb = gen.generate(sample_brief)

        evaluator = VideoEvaluator(mode=EvaluationMode.MOCK)
        result = evaluator.evaluate(sb, sample_brief)

        weights = {
            "brand_consistency": 0.20,
            "product_fidelity": 0.25,
            "motion_naturalness": 0.20,
            "selling_point_clarity": 0.20,
            "promotion_safety": 0.15,
        }
        expected = (
            0.20 * 85 + 0.25 * 80 + 0.20 * 78 + 0.20 * 82 + 0.15 * 90
        )
        assert abs(result.total_score - expected) < 0.1

    def test_brand_name_missing_reduces_score(self, sample_brief):
        # 直接构造一个不含品牌名的情况来测试
        from ai_video_workflow.models import Shot, Storyboard
        shots = [
            Shot(start_time=0, end_time=3, duration=3, subject="产品A",
                 narrative_goal="展示", text_overlay=""),
            Shot(start_time=3, end_time=6, duration=3, subject="产品A",
                 narrative_goal="展示", text_overlay=""),
            Shot(start_time=6, end_time=9, duration=3, subject="产品A",
                 narrative_goal="展示", text_overlay=""),
            Shot(start_time=9, end_time=12, duration=3, subject="产品A",
                 narrative_goal="展示", text_overlay=""),
            Shot(start_time=12, end_time=15, duration=3, subject="产品A",
                 narrative_goal="展示", text_overlay=""),
        ]
        sb = Storyboard(project_id="test", duration_seconds=15, aspect_ratio="9:16", shots=shots)

        brief_no_brand = sample_brief.model_copy()
        brief_no_brand.product_name = "NotInAnyShot"
        brief_no_brand.brand_keywords = []

        evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
        result = evaluator.evaluate(sb, brief_no_brand)

        # 品牌名称未在内容中出现，应影响品牌一致性评分
        assert result.brand_consistency.score <= 85


class TestEvaluationCriterion:
    def test_valid_range(self):
        with pytest.raises(Exception):
            EvaluationCriterion(score=150)

    def test_defaults(self):
        c = EvaluationCriterion(score=75)
        assert c.confidence == 0.8
        assert c.evidence == []
        assert c.problems == []
