"""风险检查和审核模块."""

from __future__ import annotations

import re
from typing import Any

from .config import ConfigLoader


class RiskChecker:
    """宣传风险检查器.

    基于配置的风险规则对文本内容进行风险词检查。
    支持高风险/中风险关键词匹配和免责声明检查。
    """

    def __init__(self) -> None:
        self._rules: dict[str, Any] = {}
        self._load_rules()

    def _load_rules(self) -> None:
        """加载风险规则."""
        try:
            self._rules = ConfigLoader.get_risk_rules()
        except Exception:
            self._rules = {}

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------

    def check_text(self, text: str) -> dict[str, Any]:
        """检查单段文本中的风险.

        Args:
            text: 待检查文本

        Returns:
            {
                "has_risk": bool,
                "high_risk_hits": list[dict],  # [{"keyword": ..., "category": ...}]
                "medium_risk_hits": list[dict],
                "total_hits": int,
            }
        """
        result: dict[str, Any] = {
            "has_risk": False,
            "high_risk_hits": [],
            "medium_risk_hits": [],
            "total_hits": 0,
        }

        high_risk = self._rules.get("high_risk_keywords", {})
        for category, keywords in high_risk.items():
            for kw in keywords:
                if kw in text:
                    result["high_risk_hits"].append({"keyword": kw, "category": category})
                    result["has_risk"] = True

        medium_risk = self._rules.get("medium_risk_keywords", [])
        for kw in medium_risk:
            if kw in text:
                result["medium_risk_hits"].append({"keyword": kw})
                result["has_risk"] = True

        result["total_hits"] = len(result["high_risk_hits"]) + len(result["medium_risk_hits"])
        return result

    def check_multiple_texts(self, texts: dict[str, str]) -> dict[str, Any]:
        """检查多段文本（如各个镜头的提示词）.

        Args:
            texts: {"shot_id": "text", ...}

        Returns:
            汇总的风险检查结果
        """
        all_high: list[dict[str, Any]] = []
        all_medium: list[dict[str, Any]] = []
        per_shot: dict[str, dict[str, Any]] = {}

        for shot_id, text in texts.items():
            result = self.check_text(text)
            per_shot[shot_id] = result
            all_high.extend(
                {**h, "shot_id": shot_id} for h in result["high_risk_hits"]
            )
            all_medium.extend(
                {**m, "shot_id": shot_id} for m in result["medium_risk_hits"]
            )

        return {
            "has_risk": bool(all_high or all_medium),
            "high_risk_hits": all_high,
            "medium_risk_hits": all_medium,
            "total_hits": len(all_high) + len(all_medium),
            "per_shot": per_shot,
        }

    def check_disclaimer(self, text: str, required_disclaimers: list[str]) -> dict[str, Any]:
        """检查是否包含必要的免责声明.

        Args:
            text: 检查文本
            required_disclaimers: 需要出现的免责声明列表

        Returns:
            {"all_present": bool, "missing": list[str]}
        """
        missing = []
        for disclaimer in required_disclaimers:
            if disclaimer not in text:
                missing.append(disclaimer)

        return {
            "all_present": len(missing) == 0,
            "missing": missing,
        }

    def requires_manual_review(self, check_result: dict[str, Any]) -> bool:
        """判断是否需要人工审核.

        Args:
            check_result: check_text 或 check_multiple_texts 的结果

        Returns:
            是否需要人工审核
        """
        # 高风险词命中 → 人工审核
        if check_result.get("high_risk_hits"):
            return True
        # 中风险词 >= 3 → 人工审核
        if len(check_result.get("medium_risk_hits", [])) >= 3:
            return True
        return False

    def get_risk_categories(self) -> list[str]:
        """获取所有风险类别."""
        high_risk = self._rules.get("high_risk_keywords", {})
        return list(high_risk.keys())

    def reload(self) -> None:
        """重新加载规则."""
        ConfigLoader.clear_cache()
        self._load_rules()
