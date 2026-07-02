"""视频评估模块.

支持 rule_based、manual、multimodal_adapter (LLM) 和 mock 四种评估模式。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

from .config import ConfigLoader
from .models import (
    EvaluationCriterion,
    EvaluationMode,
    EvaluationResult,
    ProductBrief,
    Shot,
    Storyboard,
)
from .risk import RiskChecker

logger = logging.getLogger(__name__)


def _get_llm():
    """延迟加载 LLM 客户端."""
    try:
        from .llm import LLMClient
        return LLMClient()
    except Exception as e:
        logger.warning("LLM 客户端不可用: %s", e)
        return None


class VideoEvaluator:
    """视频评估器.

    对生成的视频从五个维度进行评估：
    - 品牌一致性
    - 产品还原度
    - 运动自然度
    - 卖点清晰度
    - 宣传风险

    评估模式：
    - rule_based: 基于规则自动评估
    - manual: 人工打分
    - multimodal_adapter: 多模态模型（预留接口）
    - mock: 测试用模拟评分
    """

    def __init__(self, mode: EvaluationMode = EvaluationMode.RULE_BASED) -> None:
        self.mode = mode
        self._risk_checker = RiskChecker()
        self._weights = ConfigLoader.get_evaluation_weights()

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------

    def evaluate(
        self,
        storyboard: Storyboard,
        brief: ProductBrief,
        media_info_list: list[dict[str, Any]] | None = None,
        manual_scores: dict[str, float] | None = None,
        shot_id: str = "",
    ) -> EvaluationResult:
        """执行评估.

        Args:
            storyboard: 分镜
            brief: 产品信息
            media_info_list: 媒体元数据列表（可选）
            manual_scores: 人工评分（manual 模式）
            shot_id: 特定镜头 ID（空则评估全部）

        Returns:
            EvaluationResult
        """
        if self.mode == EvaluationMode.MANUAL:
            return self._evaluate_manual(brief, manual_scores)
        elif self.mode == EvaluationMode.MOCK:
            return self._evaluate_mock(brief)
        else:
            return self._evaluate_rule_based(storyboard, brief, media_info_list, shot_id)

    def evaluate_shot(
        self,
        shot: Shot,
        brief: ProductBrief,
        media_info: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """评估单个镜头.

        Returns:
            各维度评估的字典
        """
        return {
            "brand_consistency": self._check_brand_consistency(shot, brief),
            "product_fidelity": self._check_product_fidelity(shot, brief),
            "motion_naturalness": self._check_motion_naturalness(shot, media_info),
            "selling_point_clarity": self._check_selling_point_clarity(shot),
            "promotion_safety": self._check_promotion_safety(shot, brief),
        }

    # ------------------------------------------------------------------
    # LLM 增强评估
    # ------------------------------------------------------------------

    def evaluate_with_llm(
        self,
        storyboard: Storyboard,
        brief: ProductBrief,
        shot_id: str = "",
    ) -> EvaluationResult:
        """使用 LLM 进行智能评估.

        将分镜和产品信息发送给 LLM，让 AI 从五个维度打分，
        返回结构化的评估结果。

        Args:
            storyboard: 分镜
            brief: 产品信息
            shot_id: 可选，评估特定镜头

        Returns:
            EvaluationResult
        """
        llm = _get_llm()
        if llm is None or not llm.is_configured:
            logger.warning("LLM 不可用，回退到 rule_based 模式")
            return self._evaluate_rule_based(storyboard, brief, shot_id=shot_id)

        # 构建评估 prompt
        shots_summary = self._build_shots_summary(storyboard, shot_id)
        prompt = self._build_evaluation_prompt(brief, shots_summary)

        try:
            result = llm.chat_json(
                prompt=prompt,
                system_prompt=self._EVAL_SYSTEM_PROMPT,
                temperature=0.3,
                timeout=300,
                max_tokens=4096,
            )

            if not result["success"] or result["data"] is None:
                logger.warning("LLM 评估失败: %s，回退到 rule_based", result.get("error", ""))
                return self._evaluate_rule_based(storyboard, brief, shot_id=shot_id)

            return self._parse_llm_result(brief, result["data"])

        except Exception as e:
            logger.error("LLM 评估异常: %s，回退到 rule_based", e)
            return self._evaluate_rule_based(storyboard, brief, shot_id=shot_id)

    _EVAL_SYSTEM_PROMPT = """你是一个专业的 AI 短视频评估专家。你需要对视频分镜和提示词进行多维度评估。

评估维度：
1. 品牌一致性 (brand_consistency)：品牌名称、关键词、品牌色、CTA 是否在分镜中体现
2. 产品还原度 (product_fidelity)：产品外观描述是否准确，必选元素是否覆盖，有无禁止元素
3. 运动自然度 (motion_naturalness)：运镜方式是否合理，相邻镜头运动是否协调
4. 卖点清晰度 (selling_point_clarity)：核心卖点是否被覆盖，是否在字幕中体现
5. 宣传安全性 (promotion_safety)：是否包含绝对化用语、医疗承诺等风险词

请严格按以下 JSON 格式输出（不要输出其他内容）：
{
  "brand_consistency": {"score": 0-100的数字, "evidence": ["证据1"], "problems": ["问题1"], "suggestions": ["建议1"]},
  "product_fidelity": {"score": 0-100的数字, "evidence": ["证据1"], "problems": ["问题1"], "suggestions": ["建议1"]},
  "motion_naturalness": {"score": 0-100的数字, "evidence": ["证据1"], "problems": ["问题1"], "suggestions": ["建议1"]},
  "selling_point_clarity": {"score": 0-100的数字, "evidence": ["证据1"], "problems": ["问题1"], "suggestions": ["建议1"]},
  "promotion_safety": {"score": 0-100的数字, "evidence": ["证据1"], "problems": ["问题1"], "suggestions": ["建议1"]},
  "requires_manual_review": true或false,
  "overall_comment": "整体评价，一句话"
}"""

    @staticmethod
    def _build_shots_summary(storyboard: Storyboard, shot_id: str = "") -> str:
        """构建镜头摘要文本（精简版，控制 token 消耗）."""
        lines = []
        for shot in storyboard.shots:
            if shot_id and shot.shot_id != shot_id:
                continue
            lines.append(
                f"镜头 {shot.shot_id} ({shot.start_time:.0f}-{shot.end_time:.0f}s): "
                f"目标={shot.narrative_goal[:60]}; 主体={shot.subject}; "
                f"景别={shot.shot_size}; 运镜={shot.camera_movement}; "
                f"字幕={shot.text_overlay or '(无)'}; "
                f"正向提示词={shot.positive_prompt[:200]}"
            )
        return "\n".join(lines)

    @staticmethod
    def _build_evaluation_prompt(brief: ProductBrief, shots_summary: str) -> str:
        """构建 LLM 评估 prompt."""
        return f"""请评估以下短视频分镜：

## 产品信息
- 产品: {brief.product_name}
- 类别: {brief.category}
- 描述: {brief.product_description}
- 卖点: {', '.join(brief.selling_points)}
- 品牌关键词: {', '.join(brief.brand_keywords)}
- 品牌色: {', '.join(brief.brand_colors)}
- 必选元素: {', '.join(brief.required_elements)}
- 禁止元素: {', '.join(brief.forbidden_elements)}
- 免责声明: {', '.join(brief.required_disclaimer)}
- 风险词规避: {', '.join(brief.risk_keywords)}

## 分镜内容
{shots_summary}

请从五个维度评估并输出 JSON。"""

    def _parse_llm_result(
        self, brief: ProductBrief, data: dict[str, Any]
    ) -> EvaluationResult:
        """解析 LLM 返回的 JSON 为 EvaluationResult.

        容错处理：LLM 可能返回不完整的 JSON 或空对象，
        此时使用默认值。
        """
        result = EvaluationResult(
            project_id=brief.project_id,
            mode=EvaluationMode.MULTIMODAL,
        )

        dims_map = {
            "brand_consistency": "brand_consistency",
            "product_fidelity": "product_fidelity",
            "motion_naturalness": "motion_naturalness",
            "selling_point_clarity": "selling_point_clarity",
            "promotion_safety": "promotion_safety",
        }

        for json_key, attr_name in dims_map.items():
            dim_data = data.get(json_key, None)

            # 容错：非 dict 或为 None 时用默认值
            if not isinstance(dim_data, dict) or not dim_data:
                dim_data = {}

            score = float(dim_data.get("score", 70)) if dim_data.get("score") is not None else 70.0
            score = max(0, min(100, score))

            criterion = EvaluationCriterion(
                score=score,
                evidence=dim_data.get("evidence", []) if isinstance(dim_data.get("evidence"), list) else [],
                problems=dim_data.get("problems", []) if isinstance(dim_data.get("problems"), list) else [],
                suggestions=dim_data.get("suggestions", []) if isinstance(dim_data.get("suggestions"), list) else [],
                confidence=0.85,
            )
            setattr(result, attr_name, criterion)

        result.requires_manual_review = bool(data.get("requires_manual_review", False))
        result.reviewer_notes = str(data.get("overall_comment", ""))
        result.compute_total(self._weights)
        return result

    # ------------------------------------------------------------------
    # Rule-based 评估
    # ------------------------------------------------------------------

    def _evaluate_rule_based(
        self,
        storyboard: Storyboard,
        brief: ProductBrief,
        media_info_list: list[dict[str, Any]] | None = None,
        shot_id: str = "",
    ) -> EvaluationResult:
        """基于规则的自动评估."""

        # 收集所有提示词文本
        all_text = ""
        per_shot_texts: dict[str, str] = {}
        for shot in storyboard.shots:
            if shot_id and shot.shot_id != shot_id:
                continue
            text = (
                shot.positive_prompt
                + " "
                + shot.negative_prompt
                + " "
                + shot.text_overlay
                + " "
                + shot.subject
                + " "
                + shot.action
                + " "
                + shot.scene
            )
            all_text += text + " "
            per_shot_texts[shot.shot_id] = text

        # 品牌一致性
        brand = self._evaluate_brand_consistency(storyboard, brief, all_text)

        # 产品还原度
        product = self._evaluate_product_fidelity(brief, all_text)

        # 运动自然度
        motion = self._evaluate_motion_naturalness(storyboard, media_info_list)

        # 卖点清晰度
        selling = self._evaluate_selling_point_clarity(storyboard, brief, all_text)

        # 宣传风险
        safety = self._evaluate_promotion_safety(brief, all_text, per_shot_texts)

        result = EvaluationResult(
            project_id=brief.project_id,
            shot_id=shot_id,
            mode=EvaluationMode.RULE_BASED,
            brand_consistency=brand,
            product_fidelity=product,
            motion_naturalness=motion,
            selling_point_clarity=selling,
            promotion_safety=safety,
        )

        result.compute_total(self._weights)

        # 高风险 → 人工审核
        if self._risk_checker.requires_manual_review(
            self._risk_checker.check_text(all_text)
        ):
            result.requires_manual_review = True
            result.reviewer_notes = "检测到高风险关键词，建议人工复审核。"

        return result

    # ------------------------------------------------------------------
    # 各维度评估
    # ------------------------------------------------------------------

    def _evaluate_brand_consistency(
        self, storyboard: Storyboard, brief: ProductBrief, all_text: str
    ) -> EvaluationCriterion:
        score = 80.0
        evidence: list[str] = []
        problems: list[str] = []
        suggestions: list[str] = []

        # 品牌名称是否出现
        if brief.product_name and brief.product_name in all_text:
            score += 5
            evidence.append(f"品牌名称 '{brief.product_name}' 出现在内容中")
        else:
            score -= 15
            problems.append("品牌名称未出现")
            suggestions.append("确保在字幕或旁白中包含品牌名称")

        # 品牌关键词
        kw_found = 0
        for kw in brief.brand_keywords:
            if kw in all_text:
                kw_found += 1
        if brief.brand_keywords:
            coverage = kw_found / len(brief.brand_keywords)
            if coverage >= 0.5:
                score += 5
                evidence.append(f"品牌关键词覆盖 {coverage:.0%}")
            else:
                score -= 10
                problems.append(f"品牌关键词覆盖率低 ({kw_found}/{len(brief.brand_keywords)})")
                suggestions.append("增加品牌关键词的使用")

        # 品牌色
        if brief.brand_colors:
            color_in_text = any(c.lower() in all_text.lower() for c in brief.brand_colors)
            if color_in_text:
                score += 2
                evidence.append("品牌色在描述中提及")

        # CTA 检查（最后一个镜头）
        last_shot = storyboard.shots[-1] if storyboard.shots else None
        if last_shot:
            cta_keywords = ["关注", "点击", "购买", "了解", "下单", "品牌", brief.product_name]
            if any(kw in last_shot.text_overlay + last_shot.narrative_goal for kw in cta_keywords):
                score += 3
                evidence.append("最后镜头包含 CTA")
            else:
                score -= 5
                problems.append("最后镜头缺少 CTA")
                suggestions.append("在最后镜头添加品牌 CTA")

        score = max(0, min(100, score))
        return EvaluationCriterion(
            score=score, evidence=evidence, problems=problems,
            suggestions=suggestions, confidence=0.7,
        )

    def _evaluate_product_fidelity(
        self, brief: ProductBrief, all_text: str
    ) -> EvaluationCriterion:
        score = 75.0
        evidence: list[str] = []
        problems: list[str] = []
        suggestions: list[str] = []

        # 产品描述关键词是否出现
        desc_words = brief.product_description.replace("、", " ").replace("，", " ").split()
        desc_found = sum(1 for w in desc_words if w in all_text)
        if desc_words:
            ratio = desc_found / len(desc_words)
            if ratio >= 0.3:
                evidence.append(f"产品描述词匹配率 {ratio:.0%}")
                score += ratio * 10
            else:
                problems.append(f"产品描述匹配率低 ({ratio:.0%})")
                suggestions.append("提示词中增加产品外观描述")
                score -= 10

        # 必选元素
        if brief.required_elements:
            found_elems = sum(1 for e in brief.required_elements if e in all_text)
            coverage = found_elems / len(brief.required_elements)
            if coverage >= 0.8:
                evidence.append(f"必选元素覆盖 {coverage:.0%}")
                score += 5
            else:
                problems.append(f"必选元素缺失 ({found_elems}/{len(brief.required_elements)})")
                suggestions.append("确保所有必选元素在分镜中出现")
                score -= (1 - coverage) * 20

        # 禁止元素
        if brief.forbidden_elements:
            forbidden_found = [e for e in brief.forbidden_elements if e in all_text]
            if forbidden_found:
                problems.append(f"检测到禁止元素: {', '.join(forbidden_found)}")
                score -= len(forbidden_found) * 15
                suggestions.append(f"移除禁止元素: {', '.join(forbidden_found)}")

        score = max(0, min(100, score))
        return EvaluationCriterion(
            score=score, evidence=evidence, problems=problems,
            suggestions=suggestions, confidence=0.65,
        )

    def _evaluate_motion_naturalness(
        self,
        storyboard: Storyboard,
        media_info_list: list[dict[str, Any]] | None = None,
    ) -> EvaluationCriterion:
        score = 75.0
        evidence: list[str] = []
        problems: list[str] = []
        suggestions: list[str] = []

        shots = storyboard.shots

        # 检查运动方向突变
        for i in range(len(shots) - 1):
            curr = shots[i]
            next_s = shots[i + 1]
            if (curr.movement_direction
                    and next_s.movement_direction
                    and curr.movement_direction != next_s.movement_direction):
                # 突变检查：如从左到右→从右到左
                opposing = {
                    "左到右": "右到左",
                    "右到左": "左到右",
                    "前向": "后向",
                    "后向": "前向",
                    "顺时针": "逆时针",
                    "逆时针": "顺时针",
                }
                if opposing.get(curr.movement_direction) == next_s.movement_direction:
                    problems.append(
                        f"镜头 {curr.shot_id}→{next_s.shot_id} 运动方向突变"
                    )
                    score -= 10

        # 检查运动速度一致性
        speeds = [s.movement_speed for s in shots if s.movement_speed]
        if len(speeds) >= 2:
            # 速度变化检查
            speed_values = {"slow": 0.3, "medium": 0.5, "fast": 0.8}
            for i in range(len(speeds) - 1):
                diff = abs(
                    speed_values.get(speeds[i], 0.5)
                    - speed_values.get(speeds[i + 1], 0.5)
                )
                if diff > 0.3:
                    problems.append("相邻镜头运动速度变化过大")
                    score -= 5
                    break

        # 如果有媒体信息，检查抖动等
        if media_info_list:
            for mi in media_info_list:
                if mi.get("fps", 0) < 24:
                    problems.append(f"帧率过低: {mi.get('fps')}fps")
                    score -= 5

        score = max(0, min(100, score))
        return EvaluationCriterion(
            score=score, evidence=evidence, problems=problems,
            suggestions=suggestions, confidence=0.6,
        )

    def _evaluate_selling_point_clarity(
        self, storyboard: Storyboard, brief: ProductBrief, all_text: str
    ) -> EvaluationCriterion:
        score = 70.0
        evidence: list[str] = []
        problems: list[str] = []
        suggestions: list[str] = []

        # 统计卖点覆盖
        if brief.selling_points:
            covered = 0
            for sp in brief.selling_points:
                if sp in all_text:
                    covered += 1
            coverage = covered / len(brief.selling_points)
            if coverage >= 0.6:
                score += coverage * 15
                evidence.append(f"卖点覆盖 {coverage:.0%} ({covered}/{len(brief.selling_points)})")
            else:
                score -= 15
                problems.append(f"核心卖点覆盖率低 ({covered}/{len(brief.selling_points)})")
                suggestions.append("在更多镜头中融入核心卖点")

        # 卖点出现位置（理想：中间镜头）
        middle_shots = storyboard.shots[1:-1] if len(storyboard.shots) > 2 else storyboard.shots
        middle_text = " ".join(
            s.positive_prompt + s.text_overlay for s in middle_shots
        )
        sp_in_middle = any(sp in middle_text for sp in brief.selling_points)
        if sp_in_middle:
            score += 5
            evidence.append("卖点在核心位置出现")

        # 字幕是否表达卖点
        overlay_text = " ".join(s.text_overlay for s in storyboard.shots)
        sp_in_overlay = any(sp in overlay_text for sp in brief.selling_points)
        if sp_in_overlay:
            score += 5
            evidence.append("卖点通过字幕呈现")
        else:
            score -= 5
            suggestions.append("建议在字幕中明确展示核心卖点")

        score = max(0, min(100, score))
        return EvaluationCriterion(
            score=score, evidence=evidence, problems=problems,
            suggestions=suggestions, confidence=0.7,
        )

    def _evaluate_promotion_safety(
        self, brief: ProductBrief, all_text: str,
        per_shot_texts: dict[str, str],
    ) -> EvaluationCriterion:
        score = 85.0
        evidence: list[str] = []
        problems: list[str] = []
        suggestions: list[str] = []

        # 风险词检查
        risk_result = self._risk_checker.check_text(all_text)
        if risk_result["high_risk_hits"]:
            for hit in risk_result["high_risk_hits"]:
                problems.append(
                    f"高风险词: '{hit['keyword']}' (类别: {hit['category']})"
                )
                score -= 15

        if risk_result["medium_risk_hits"]:
            for hit in risk_result["medium_risk_hits"]:
                problems.append(f"中风险词: '{hit['keyword']}'")
                score -= 5

        # 免责声明检查
        if brief.required_disclaimer:
            disclaimer_result = self._risk_checker.check_disclaimer(
                all_text, brief.required_disclaimer
            )
            if disclaimer_result["all_present"]:
                evidence.append("所有必需免责声明已包含")
                score += 5
            else:
                missing = disclaimer_result["missing"]
                problems.append(f"缺少免责声明: {', '.join(missing)}")
                score -= 10
                suggestions.append(f"添加免责声明: {', '.join(missing)}")

        # 用户自定义风险词
        if brief.risk_keywords:
            found_risk = [kw for kw in brief.risk_keywords if kw in all_text]
            if found_risk:
                problems.append(f"检测到自定义风险词: {', '.join(found_risk)}")
                score -= len(found_risk) * 10
                suggestions.append("规避自定义风险词")

        if not risk_result["high_risk_hits"] and not risk_result["medium_risk_hits"]:
            evidence.append("未检测到风险词")

        score = max(0, min(100, score))
        return EvaluationCriterion(
            score=score, evidence=evidence, problems=problems,
            suggestions=suggestions, confidence=0.8,
        )

    # ------------------------------------------------------------------
    # 单镜头检查
    # ------------------------------------------------------------------

    def _check_brand_consistency(self, shot: Shot, brief: ProductBrief) -> dict[str, Any]:
        text = shot.positive_prompt + shot.text_overlay
        return {"product_name_present": brief.product_name in text}

    def _check_product_fidelity(self, shot: Shot, brief: ProductBrief) -> dict[str, Any]:
        text = shot.positive_prompt
        desc_match = any(w in text for w in brief.product_description.split()[:3])
        return {"description_matched": desc_match}

    def _check_motion_naturalness(
        self, shot: Shot, media_info: dict[str, Any] | None
    ) -> dict[str, Any]:
        result: dict[str, Any] = {"movement_defined": bool(shot.camera_movement)}
        if media_info:
            result["fps"] = media_info.get("fps", 0)
        return result

    def _check_selling_point_clarity(self, shot: Shot) -> dict[str, Any]:
        return {"has_selling_point": bool(shot.selling_point)}

    def _check_promotion_safety(self, shot: Shot, brief: ProductBrief) -> dict[str, Any]:
        text = shot.positive_prompt + shot.negative_prompt + shot.text_overlay
        risk = self._risk_checker.check_text(text)
        return {"has_risk": risk["has_risk"], "hits": risk["total_hits"]}

    # ------------------------------------------------------------------
    # Manual / Mock 模式
    # ------------------------------------------------------------------

    def _evaluate_manual(
        self, brief: ProductBrief,
        manual_scores: dict[str, float] | None = None,
    ) -> EvaluationResult:
        """人工评分."""
        scores = manual_scores or {}
        return self._build_result(
            brief,
            brand_score=scores.get("brand_consistency", 0),
            product_score=scores.get("product_fidelity", 0),
            motion_score=scores.get("motion_naturalness", 0),
            selling_score=scores.get("selling_point_clarity", 0),
            safety_score=scores.get("promotion_safety", 0),
            confidence=1.0,
        )

    def _evaluate_mock(self, brief: ProductBrief) -> EvaluationResult:
        """Mock 评分（固定值，测试用）."""
        return self._build_result(
            brief,
            brand_score=85.0,
            product_score=80.0,
            motion_score=78.0,
            selling_score=82.0,
            safety_score=90.0,
            confidence=0.9,
        )

    def _build_result(
        self,
        brief: ProductBrief,
        brand_score: float,
        product_score: float,
        motion_score: float,
        selling_score: float,
        safety_score: float,
        confidence: float,
    ) -> EvaluationResult:
        result = EvaluationResult(
            project_id=brief.project_id,
            mode=self.mode,
            brand_consistency=EvaluationCriterion(
                score=brand_score, confidence=confidence,
            ),
            product_fidelity=EvaluationCriterion(
                score=product_score, confidence=confidence,
            ),
            motion_naturalness=EvaluationCriterion(
                score=motion_score, confidence=confidence,
            ),
            selling_point_clarity=EvaluationCriterion(
                score=selling_score, confidence=confidence,
            ),
            promotion_safety=EvaluationCriterion(
                score=safety_score, confidence=confidence,
            ),
        )
        result.compute_total(self._weights)
        return result
