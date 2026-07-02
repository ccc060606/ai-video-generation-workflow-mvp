"""风格参数解析测试."""

import pytest

from ai_video_workflow.parameter_parser import StyleParameterParser


class TestStyleParameterParser:
    def test_known_style_returns_params(self):
        parser = StyleParameterParser()
        params = parser.parse(["高级感"])
        assert "shot_sizes" in params
        assert "特写" in params["shot_sizes"]

    def test_multiple_styles_merge(self):
        parser = StyleParameterParser()
        params = parser.parse(["高级感", "极简"])
        # 后面的覆盖前面的
        assert "lighting" in params

    def test_unknown_style_does_not_crash(self):
        parser = StyleParameterParser()
        params = parser.parse(["不存在的风格关键词"])
        assert params == {}

    def test_dynamic_movement_returns_movement_types(self):
        parser = StyleParameterParser()
        params = parser.parse(["动态运镜"])
        assert "movement_types" in params
        assert len(params["movement_types"]) > 0

    def test_add_style_dynamically(self):
        parser = StyleParameterParser()
        parser.add_style("我的自定义风格", {"shot_sizes": ["全景"], "lighting": "顶光"})
        params = parser.parse(["我的自定义风格"])
        assert params["shot_sizes"] == ["全景"]
        assert params["lighting"] == "顶光"

    def test_list_known_styles(self):
        parser = StyleParameterParser()
        styles = parser.list_known_styles()
        assert "高级感" in styles
        assert len(styles) > 0

    def test_get_style_detail(self):
        parser = StyleParameterParser()
        detail = parser.get_style_detail("科技感")
        assert detail is not None
        assert "color_palette" in detail

    def test_get_nonexistent_style_returns_none(self):
        parser = StyleParameterParser()
        detail = parser.get_style_detail("不存在的风格")
        assert detail is None

    def test_parse_to_shot_params(self):
        parser = StyleParameterParser()
        shot_params = parser.parse_to_shot_params(["高级感"])
        assert "shot_size" in shot_params
        assert shot_params["shot_size"] in ("特写", "中近景")

    def test_reload_clears_and_reloads(self):
        parser = StyleParameterParser()
        parser.reload()
        styles = parser.list_known_styles()
        assert "高级感" in styles
        assert len(styles) > 0
