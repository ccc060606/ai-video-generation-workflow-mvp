"""提示词构建测试."""

import pytest

from ai_video_workflow.models import Shot
from ai_video_workflow.prompt_builder import (
    BasePromptBuilder,
    JimengPromptBuilder,
    KlingPromptBuilder,
)


@pytest.fixture
def sample_shot() -> Shot:
    return Shot(
        start_time=0,
        end_time=2,
        duration=2.0,
        subject="测试精华液",
        scene="简约展示台",
        action="产品缓缓旋转",
        shot_size="特写",
        camera_angle="平视",
        camera_movement="推进",
        movement_direction="前向",
        movement_speed="slow",
        lighting="柔和侧逆光",
        color_palette="暖色调",
        composition="中心构图",
        texture="光滑",
        text_overlay="品牌名称",
    )


class TestBasePromptBuilder:
    def test_positive_prompt_contains_subject(self, sample_shot):
        builder = BasePromptBuilder()
        prompt = builder.build_positive(sample_shot)
        assert "测试精华液" in prompt

    def test_positive_prompt_contains_camera_movement(self, sample_shot):
        builder = BasePromptBuilder()
        prompt = builder.build_positive(sample_shot)
        assert "推进" in prompt

    def test_negative_prompt_contains_defaults(self, sample_shot):
        builder = BasePromptBuilder()
        negative = builder.build_negative(sample_shot)
        assert "产品结构变形" in negative
        assert "Logo错误" in negative

    def test_negative_prompt_includes_movement_specific(self, sample_shot):
        builder = BasePromptBuilder()
        negative = builder.build_negative(sample_shot)
        # 推进镜头有特定负面词
        assert "运动轨迹突变" in negative.lower() or "轨迹突变" in negative

    def test_extra_negatives_appended(self, sample_shot):
        builder = BasePromptBuilder()
        negative = builder.build_negative(sample_shot, extra_negatives=["自定义负面词"])
        assert "自定义负面词" in negative

    def test_build_all_returns_tuple(self, sample_shot):
        builder = BasePromptBuilder()
        positive, negative = builder.build_all(sample_shot, "9:16")
        assert isinstance(positive, str)
        assert isinstance(negative, str)
        assert len(positive) > 0
        assert len(negative) > 0

    def test_static_shot_has_minimal_movement_negatives(self):
        shot = Shot(
            start_time=0, end_time=2, duration=2.0,
            subject="产品", camera_movement="静态",
        )
        builder = BasePromptBuilder()
        negative = builder.build_negative(shot)
        # 静态镜头不应有运动相关负面词
        # 但默认负面词仍应存在
        assert "产品结构变形" in negative


class TestKlingPromptBuilder:
    def test_ends_with_period(self, sample_shot):
        builder = KlingPromptBuilder()
        prompt = builder.build_positive(sample_shot)
        assert prompt.endswith("。")

    def test_provider_attribute(self):
        builder = KlingPromptBuilder(model_name="kling-v1", model_version="2.0")
        assert builder.PROVIDER == "kling"
        assert builder.model_name == "kling-v1"


class TestJimengPromptBuilder:
    def test_ends_with_period(self, sample_shot):
        builder = JimengPromptBuilder()
        prompt = builder.build_positive(sample_shot)
        assert prompt.endswith("。")

    def test_provider_attribute(self):
        builder = JimengPromptBuilder(model_name="jimeng-v2")
        assert builder.PROVIDER == "jimeng"
        assert builder.model_name == "jimeng-v2"
