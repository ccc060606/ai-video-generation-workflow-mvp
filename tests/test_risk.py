"""风险检查测试."""

import pytest

from ai_video_workflow.risk import RiskChecker


class TestRiskChecker:
    def test_high_risk_keyword_detected(self):
        checker = RiskChecker()
        result = checker.check_text("本产品可以根治皮肤问题，永久有效")
        assert result["has_risk"]
        assert len(result["high_risk_hits"]) > 0

    def test_medium_risk_keyword_detected(self):
        checker = RiskChecker()
        result = checker.check_text("使用后立即见效，瞬间改善肤质")
        assert result["has_risk"]

    def test_clean_text_no_risk(self):
        checker = RiskChecker()
        result = checker.check_text("温和配方，帮助肌肤保持水润状态")
        assert not result["has_risk"]

    def test_multiple_texts_check(self):
        checker = RiskChecker()
        result = checker.check_multiple_texts({
            "shot_1": "本产品根治敏感",
            "shot_2": "使用后肌肤水润",
            "shot_3": "绝对有效永久改善",
        })
        assert result["has_risk"]
        assert result["total_hits"] > 0
        assert "shot_1" in result["per_shot"]

    def test_requires_manual_review_high_risk(self):
        checker = RiskChecker()
        result = checker.check_text("根治永久有效")
        assert checker.requires_manual_review(result)

    def test_requires_manual_review_clean(self):
        checker = RiskChecker()
        result = checker.check_text("温和配方")
        assert not checker.requires_manual_review(result)

    def test_disclaimer_check_all_present(self):
        checker = RiskChecker()
        result = checker.check_disclaimer(
            "本产品实际体验因人而异，请理性选择",
            ["实际体验因人而异"],
        )
        assert result["all_present"]

    def test_disclaimer_check_missing(self):
        checker = RiskChecker()
        result = checker.check_disclaimer(
            "本产品效果好",
            ["实际体验因人而异"],
        )
        assert not result["all_present"]
        assert "实际体验因人而异" in result["missing"]

    def test_get_risk_categories(self):
        checker = RiskChecker()
        categories = checker.get_risk_categories()
        assert "absolute" in categories or len(categories) > 0

    def test_100_percent_effective_detected(self):
        checker = RiskChecker()
        result = checker.check_text("100%有效，绝对好用")
        assert result["has_risk"]
        keywords = [h["keyword"] for h in result["high_risk_hits"]]
        assert "100%有效" in keywords or "绝对" in keywords

    def test_user_custom_risk_keywords(self):
        checker = RiskChecker()
        # 用户风险词在 brief 中定义，在 evaluator 中使用
        # 这里测试 checker 的基础能力
        result = checker.check_text("彻底解决所有问题，永不复发")
        assert result["has_risk"]
