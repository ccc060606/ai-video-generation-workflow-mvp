"""报告生成模块.

生成 JSON、CSV、Markdown 和 HTML 格式的评估和实验报告。
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Template

from .models import (
    EvaluationResult,
    ExperimentResult,
    ProductBrief,
    Storyboard,
    VariantResult,
)


# ---------------------------------------------------------------------------
# HTML 模板
# ---------------------------------------------------------------------------

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{{ title }}</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
               max-width: 960px; margin: 0 auto; padding: 2rem;
               background: #f5f5f5; color: #333; line-height: 1.6; }
        h1 { color: #1a1a1a; border-bottom: 3px solid #2563eb; padding-bottom: 0.5rem; margin-bottom: 1.5rem; }
        h2 { color: #2563eb; margin: 2rem 0 1rem; }
        h3 { margin: 1rem 0 0.5rem; }
        .card { background: white; border-radius: 8px; padding: 1.5rem; margin: 1rem 0;
                box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 1rem; }
        .score { font-size: 2rem; font-weight: bold; color: #2563eb; }
        .score-bar { height: 8px; background: #e5e7eb; border-radius: 4px; margin: 0.5rem 0; }
        .score-bar-fill { height: 100%; border-radius: 4px; background: #2563eb; }
        table { width: 100%; border-collapse: collapse; margin: 1rem 0; }
        th, td { padding: 0.75rem; text-align: left; border-bottom: 1px solid #e5e7eb; }
        th { background: #f8fafc; font-weight: 600; }
        .badge { display: inline-block; padding: 0.25rem 0.75rem; border-radius: 9999px;
                 font-size: 0.875rem; font-weight: 500; }
        .badge-success { background: #dcfce7; color: #166534; }
        .badge-warning { background: #fef9c3; color: #854d0e; }
        .badge-danger { background: #fee2e2; color: #991b1b; }
        .evidence { color: #166534; }
        .problem { color: #991b1b; }
        .suggestion { color: #854d0e; }
        .footer { margin-top: 3rem; padding-top: 1rem; border-top: 1px solid #e5e7eb;
                   color: #6b7280; font-size: 0.875rem; }
    </style>
</head>
<body>
    <h1>{{ title }}</h1>
    <p>生成时间: {{ generated_at }}</p>
    <p>项目: {{ project_id }}</p>

    <h2>评估概览</h2>
    <div class="card">
        <div class="grid">
            <div>
                <h3>总分</h3>
                <div class="score">{{ total_score }}</div>
            </div>
            <div>
                <h3>需人工审核</h3>
                <span class="badge {% if requires_review %}badge-warning{% else %}badge-success{% endif %}">
                    {{ "是" if requires_review else "否" }}
                </span>
            </div>
        </div>
    </div>

    <h2>各维度得分</h2>
    <div class="grid">
        {% for dim in dimensions %}
        <div class="card">
            <h3>{{ dim.name }}</h3>
            <div class="score">{{ dim.score }}</div>
            <div class="score-bar">
                <div class="score-bar-fill" style="width: {{ dim.score }}%"></div>
            </div>
            {% if dim.evidence %}
            <p class="evidence">✓ {{ dim.evidence[0] }}</p>
            {% endif %}
            {% if dim.problems %}
            <p class="problem">✗ {{ dim.problems[0] }}</p>
            {% endif %}
            {% if dim.suggestions %}
            <p class="suggestion">→ {{ dim.suggestions[0] }}</p>
            {% endif %}
        </div>
        {% endfor %}
    </div>

    {% if rankings %}
    <h2>实验排名</h2>
    <table>
        <thead>
            <tr>
                <th>排名</th>
                <th>变量</th>
                <th>推荐分</th>
                <th>品牌</th>
                <th>产品</th>
                <th>运动</th>
                <th>卖点</th>
                <th>安全</th>
            </tr>
        </thead>
        <tbody>
            {% for r in rankings %}
            <tr>
                <td>{{ r.rank }}</td>
                <td><strong>{{ r.variant_name }}</strong></td>
                <td>{{ r.score }}</td>
                <td>{{ r.evaluation.get('brand_consistency', '-') }}</td>
                <td>{{ r.evaluation.get('product_fidelity', '-') }}</td>
                <td>{{ r.evaluation.get('motion_naturalness', '-') }}</td>
                <td>{{ r.evaluation.get('selling_point_clarity', '-') }}</td>
                <td>{{ r.evaluation.get('promotion_safety', '-') }}</td>
            </tr>
            {% endfor %}
        </tbody>
    </table>
    {% endif %}

    {% if recommendation %}
    <h2>推荐结果</h2>
    <div class="card">
        <h3>推荐: {{ recommendation.recommended }}</h3>
        <p>{{ recommendation.reasoning }}</p>
    </div>
    {% endif %}

    <div class="footer">
        <p>AI 短视频生成与评估工作流 — 自动生成报告</p>
        <p>⚠ 自动评估只提供创意和合规初筛，不替代法务、平台或行业专业审核。</p>
    </div>
</body>
</html>"""


# ---------------------------------------------------------------------------
# 报告生成器
# ---------------------------------------------------------------------------

class ReportGenerator:
    """报告生成器."""

    def __init__(self, output_dir: Path) -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 评估报告
    # ------------------------------------------------------------------

    def generate_evaluation_report(
        self,
        result: EvaluationResult,
        brief: ProductBrief,
        formats: list[str] | None = None,
    ) -> dict[str, Path]:
        """生成评估报告.

        Args:
            result: 评估结果
            brief: 产品信息
            formats: 输出格式列表

        Returns:
            {format: file_path}
        """
        formats = formats or ["json", "md", "html"]
        output: dict[str, Path] = {}

        if "json" in formats:
            output["json"] = self._write_json("evaluation.json", result.model_dump())

        if "csv" in formats:
            output["csv"] = self._write_evaluation_csv(result)

        if "md" in formats:
            output["md"] = self._write_md("evaluation.md", self._build_evaluation_md(result, brief))

        if "html" in formats:
            html_content = self._render_html(
                title=f"评估报告 - {brief.product_name}",
                project_id=brief.project_id,
                total_score=result.total_score,
                requires_review=result.requires_manual_review,
                dimensions=self._extract_dimensions(result),
            )
            output["html"] = self._write_html("evaluation.html", html_content)

        return output

    # ------------------------------------------------------------------
    # 实验报告
    # ------------------------------------------------------------------

    def generate_experiment_report(
        self,
        exp_result: ExperimentResult,
        brief: ProductBrief,
        formats: list[str] | None = None,
    ) -> dict[str, Path]:
        """生成实验对比报告."""
        formats = formats or ["json", "csv", "md", "html"]
        output: dict[str, Path] = {}

        if "json" in formats:
            output["json"] = self._write_json(
                "experiment.json",
                {
                    "experiment_id": exp_result.experiment_id,
                    "project_id": exp_result.project_id,
                    "rankings": exp_result.rankings,
                    "recommendation": exp_result.recommendation,
                },
            )

        if "csv" in formats:
            output["csv"] = self._write_experiment_csv(exp_result)

        if "md" in formats:
            output["md"] = self._write_md(
                "experiment.md",
                self._build_experiment_md(exp_result, brief),
            )

        if "html" in formats:
            html_content = self._render_html(
                title=f"实验对比报告 - {brief.product_name}",
                project_id=brief.project_id,
                total_score=exp_result.rankings[0]["total_score"] if exp_result.rankings else 0,
                requires_review=False,
                dimensions=[],
                rankings=exp_result.rankings,
                recommendation=exp_result.recommendation,
            )
            output["html"] = self._write_html("experiment.html", html_content)

        return output

    # ------------------------------------------------------------------
    # 分镜报告
    # ------------------------------------------------------------------

    def generate_storyboard_report(
        self,
        storyboard: Storyboard,
        formats: list[str] | None = None,
    ) -> dict[str, Path]:
        """生成分镜报告."""
        formats = formats or ["json", "md"]
        output: dict[str, Path] = {}

        if "json" in formats:
            output["json"] = self._write_json(
                "storyboard.json", storyboard.model_dump()
            )

        if "md" in formats:
            md = self._build_storyboard_md(storyboard)
            output["md"] = self._write_md("storyboard.md", md)

        return output

    # ------------------------------------------------------------------
    # 构建 Markdown
    # ------------------------------------------------------------------

    def _build_evaluation_md(
        self, result: EvaluationResult, brief: ProductBrief
    ) -> str:
        lines = [
            f"# 评估报告 — {brief.product_name}",
            "",
            f"- 项目: {brief.project_id}",
            f"- 总分: **{result.total_score:.1f}** / 100",
            f"- 需人工审核: {'⚠ 是' if result.requires_manual_review else '否'}",
            f"- 生成时间: {result.created_at}",
            "",
            "## 各维度得分",
            "",
        ]

        dims = [
            ("品牌一致性", result.brand_consistency),
            ("产品还原度", result.product_fidelity),
            ("运动自然度", result.motion_naturalness),
            ("卖点清晰度", result.selling_point_clarity),
            ("宣传安全性", result.promotion_safety),
        ]

        for name, c in dims:
            bar = "█" * int(c.score / 5) + "░" * (20 - int(c.score / 5))
            lines.append(f"### {name}: {c.score:.0f}分")
            lines.append(f"`{bar}`")
            if c.evidence:
                for e in c.evidence:
                    lines.append(f"- ✅ {e}")
            if c.problems:
                for p in c.problems:
                    lines.append(f"- ❌ {p}")
            if c.suggestions:
                for s in c.suggestions:
                    lines.append(f"- 💡 {s}")
            lines.append("")

        if result.reviewer_notes:
            lines.append(f"> {result.reviewer_notes}")
            lines.append("")

        lines.append("---")
        lines.append("⚠ 自动评估只提供创意和合规初筛，不替代法务、平台或行业专业审核。")
        return "\n".join(lines)

    def _build_experiment_md(
        self, exp_result: ExperimentResult, brief: ProductBrief
    ) -> str:
        lines = [
            f"# 实验对比报告 — {brief.product_name}",
            "",
            f"- 实验: {exp_result.experiment_id}",
            f"- 生成时间: {exp_result.created_at}",
            "",
            "## 排名",
            "",
            "| 排名 | 变量 | 推荐分 | 品牌 | 产品 | 运动 | 卖点 | 安全 |",
            "|------|------|--------|------|------|------|------|------|",
        ]

        for r in exp_result.rankings:
            ev = r.get("evaluation", {})
            lines.append(
                f"| {r['rank']} | {r['variant_name']} | {r.get('score', '-')} | "
                f"{ev.get('brand_consistency', '-')} | {ev.get('product_fidelity', '-')} | "
                f"{ev.get('motion_naturalness', '-')} | {ev.get('selling_point_clarity', '-')} | "
                f"{ev.get('promotion_safety', '-')} |"
            )

        lines.append("")

        # 推荐
        rec = exp_result.recommendation
        if rec:
            lines.append("## 推荐结论")
            lines.append(f"**推荐: {rec.get('recommended', 'N/A')}**")
            lines.append(f"{rec.get('reasoning', '')}")
            lines.append("")

            # 各变量优缺点
            for r in rec.get("rankings", []):
                lines.append(f"### {r['variant_name']}")
                if r.get("pros"):
                    lines.append("优势:")
                    for p in r["pros"]:
                        lines.append(f"- {p}")
                if r.get("cons"):
                    lines.append("不足:")
                    for c in r["cons"]:
                        lines.append(f"- {c}")
                lines.append("")

        lines.append("---")
        lines.append("⚠ 自动评估只提供创意和合规初筛，不替代法务、平台或行业专业审核。")
        return "\n".join(lines)

    def _build_storyboard_md(self, storyboard: Storyboard) -> str:
        lines = [
            f"# 分镜报告 — {storyboard.project_id}",
            "",
            f"- 时长: {storyboard.duration_seconds}s",
            f"- 画幅: {storyboard.aspect_ratio}",
            f"- 镜头数: {len(storyboard.shots)}",
            f"- 生成时间: {storyboard.created_at}",
            "",
        ]

        for shot in storyboard.shots:
            lines.extend([
                f"## {shot.shot_id}: {shot.start_time:.0f}s–{shot.end_time:.0f}s ({shot.duration:.0f}s)",
                "",
                f"- 叙事目标: {shot.narrative_goal}",
                f"- 卖点: {shot.selling_point}",
                f"- 主体: {shot.subject}",
                f"- 场景: {shot.scene}",
                f"- 动作: {shot.action}",
                f"- 景别: {shot.shot_size} | 角度: {shot.camera_angle}",
                f"- 运镜: {shot.camera_movement} {shot.movement_direction} {shot.movement_speed}",
                f"- 镜头: {shot.lens_mm} | 景深: {shot.depth_of_field}",
                f"- 光线: {shot.lighting}",
                f"- 色彩: {shot.color_palette}",
                f"- 构图: {shot.composition}",
                f"- 字幕: {shot.text_overlay or '(无)'}",
                f"- 转场: {shot.transition}",
                "",
                "### 正向提示词",
                f"```\n{shot.positive_prompt}\n```",
                "",
                "### 负面提示词",
                f"```\n{shot.negative_prompt}\n```",
                "",
                "---",
                "",
            ])

        return "\n".join(lines)

    # ------------------------------------------------------------------
    # 输出辅助
    # ------------------------------------------------------------------

    def _extract_dimensions(self, result: EvaluationResult) -> list[dict[str, Any]]:
        return [
            {
                "name": "品牌一致性",
                "score": result.brand_consistency.score,
                "evidence": result.brand_consistency.evidence,
                "problems": result.brand_consistency.problems,
                "suggestions": result.brand_consistency.suggestions,
            },
            {
                "name": "产品还原度",
                "score": result.product_fidelity.score,
                "evidence": result.product_fidelity.evidence,
                "problems": result.product_fidelity.problems,
                "suggestions": result.product_fidelity.suggestions,
            },
            {
                "name": "运动自然度",
                "score": result.motion_naturalness.score,
                "evidence": result.motion_naturalness.evidence,
                "problems": result.motion_naturalness.problems,
                "suggestions": result.motion_naturalness.suggestions,
            },
            {
                "name": "卖点清晰度",
                "score": result.selling_point_clarity.score,
                "evidence": result.selling_point_clarity.evidence,
                "problems": result.selling_point_clarity.problems,
                "suggestions": result.selling_point_clarity.suggestions,
            },
            {
                "name": "宣传安全性",
                "score": result.promotion_safety.score,
                "evidence": result.promotion_safety.evidence,
                "problems": result.promotion_safety.problems,
                "suggestions": result.promotion_safety.suggestions,
            },
        ]

    def _render_html(self, **kwargs: Any) -> str:
        template = Template(HTML_TEMPLATE)
        kwargs.setdefault("generated_at", datetime.now(timezone.utc).isoformat())
        kwargs.setdefault("rankings", [])
        kwargs.setdefault("recommendation", {})
        kwargs.setdefault("dimensions", [])
        return template.render(**kwargs)

    def _write_json(self, filename: str, data: Any) -> Path:
        path = self.output_dir / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        return path

    def _write_md(self, filename: str, content: str) -> Path:
        path = self.output_dir / filename
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def _write_html(self, filename: str, content: str) -> Path:
        path = self.output_dir / filename
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def _write_evaluation_csv(self, result: EvaluationResult) -> Path:
        path = self.output_dir / "evaluation.csv"
        rows = [
            {"dimension": "brand_consistency", "score": result.brand_consistency.score,
             "confidence": result.brand_consistency.confidence,
             "problems": "; ".join(result.brand_consistency.problems)},
            {"dimension": "product_fidelity", "score": result.product_fidelity.score,
             "confidence": result.product_fidelity.confidence,
             "problems": "; ".join(result.product_fidelity.problems)},
            {"dimension": "motion_naturalness", "score": result.motion_naturalness.score,
             "confidence": result.motion_naturalness.confidence,
             "problems": "; ".join(result.motion_naturalness.problems)},
            {"dimension": "selling_point_clarity", "score": result.selling_point_clarity.score,
             "confidence": result.selling_point_clarity.confidence,
             "problems": "; ".join(result.selling_point_clarity.problems)},
            {"dimension": "promotion_safety", "score": result.promotion_safety.score,
             "confidence": result.promotion_safety.confidence,
             "problems": "; ".join(result.promotion_safety.problems)},
        ]
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["dimension", "score", "confidence", "problems"])
            writer.writeheader()
            writer.writerows(rows)
        return path

    def _write_experiment_csv(self, exp_result: ExperimentResult) -> Path:
        path = self.output_dir / "experiment_rankings.csv"
        fieldnames = [
            "rank", "variant_name", "score",
            "brand_consistency", "product_fidelity", "motion_naturalness",
            "selling_point_clarity", "promotion_safety",
        ]
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in exp_result.rankings:
                row = {**r}
                ev = r.get("evaluation", {})
                row.update(ev)
                writer.writerow(row)
        return path
