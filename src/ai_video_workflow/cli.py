"""CLI 命令行接口."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# Windows 控制台 UTF-8 支持
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import typer
import yaml

from . import __version__
from .config import ConfigLoader
from .evaluator import EvaluationMode, VideoEvaluator
from .experiment import ExperimentRunner, load_experiment
from .manifest import ManifestManager
from .media_processor import MediaProcessor
from .models import (
    Experiment,
    ExperimentResult,
    GenerationRecord,
    GenerationStatus,
    ProductBrief,
    VariantConfig,
    VariantResult,
)
from .parameter_parser import StyleParameterParser
from .prompt_builder import JimengPromptBuilder, KlingPromptBuilder
from .providers.manual import ManualProvider
from .providers.mock import MockProvider
from .recommender import Recommender
from .report import ReportGenerator
from .risk import RiskChecker
from .storyboard import StoryboardGenerator

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("ai_video_workflow")

app = typer.Typer(
    name="ai-video",
    help="AI 短视频生成与评估工作流",
    add_completion=False,
)


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------

def _load_brief(path: Path) -> ProductBrief:
    """从 YAML 加载 ProductBrief."""
    if not path.exists():
        raise typer.BadParameter(f"文件不存在: {path}")
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return ProductBrief(**data)


def _setup_project_dir(project_dir: Path) -> Path:
    """初始化项目目录结构."""
    project_dir = Path(project_dir).resolve()
    dirs = ConfigLoader.get_output_dirs()
    for subdir in dirs.values():
        (project_dir / subdir).mkdir(parents=True, exist_ok=True)
    return project_dir


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------

@app.command()
def init(
    project_dir: str = typer.Argument(..., help="项目目录路径"),
) -> None:
    """初始化项目目录结构."""
    path = _setup_project_dir(Path(project_dir))
    typer.echo(f"✅ 项目目录已初始化: {path}")
    dirs = ConfigLoader.get_output_dirs()
    for name, subdir in dirs.items():
        typer.echo(f"  📁 {subdir}/")


# ---------------------------------------------------------------------------
# storyboard
# ---------------------------------------------------------------------------

@app.command()
def storyboard_generate(
    brief: str = typer.Option(..., "--brief", "-b", help="产品 Brief YAML 文件路径"),
    output: str = typer.Option("", "--output", "-o", help="输出目录"),
    format: str = typer.Option("json,md", "--format", "-f", help="输出格式 (json,md,csv)"),
) -> None:
    """生成分镜."""
    brief_path = Path(brief)
    brief_obj = _load_brief(brief_path)

    gen = StoryboardGenerator()
    storyboard = gen.generate(brief_obj)

    # 输出
    out_dir = Path(output) if output else Path.cwd() / "output" / brief_obj.project_id
    out_dir.mkdir(parents=True, exist_ok=True)

    from .report import ReportGenerator
    rg = ReportGenerator(out_dir)
    formats = [f.strip() for f in format.split(",")]
    files = rg.generate_storyboard_report(storyboard, formats=formats)

    typer.echo(f"✅ 分镜生成完成 ({len(storyboard.shots)} 个镜头, {storyboard.duration_seconds}s)")
    for fmt, fpath in files.items():
        typer.echo(f"  📄 {fmt}: {fpath}")


# ---------------------------------------------------------------------------
# prompts export
# ---------------------------------------------------------------------------

@app.command()
def prompts_export(
    brief: str = typer.Option(..., "--brief", "-b", help="产品 Brief YAML 文件路径"),
    provider: str = typer.Option(..., "--provider", "-p", help="目标平台 (kling, jimeng)"),
    output: str = typer.Option("", "--output", "-o", help="输出目录"),
) -> None:
    """导出提示词任务包."""
    brief_path = Path(brief)
    brief_obj = _load_brief(brief_path)

    # 生成分镜
    gen = StoryboardGenerator()
    storyboard = gen.generate(brief_obj)

    # 选择 Provider
    if provider == "kling":
        p = KlingPromptBuilder()
    elif provider == "jimeng":
        p = JimengPromptBuilder()
    else:
        raise typer.BadParameter(f"不支持的 Provider: {provider}，请使用 kling 或 jimeng")

    mp = ManualProvider()
    out_dir = Path(output) if output else Path.cwd() / "output" / brief_obj.project_id / "prompts" / provider
    mp.set_export_dir(out_dir)

    tasks = []
    for i, shot in enumerate(storyboard.shots):
        # 构建提示词
        positive, negative = p.build_all(shot, brief_obj.aspect_ratio, shot_index=i)
        shot.positive_prompt = positive
        shot.negative_prompt = negative

        task = mp.export_task(shot, brief_obj.project_id, brief_obj.aspect_ratio,
                              model_name=f"{provider}-user-specified")
        tasks.append(task)

    typer.echo(f"✅ 已导出 {len(tasks)} 个提示词任务到: {out_dir}")
    for t in tasks:
        typer.echo(f"  📋 {t.task_id}.json — 镜头 {t.shot_id} ({t.duration_seconds:.0f}s)")


# ---------------------------------------------------------------------------
# result import
# ---------------------------------------------------------------------------

@app.command()
def result_import(
    task: str = typer.Option(..., "--task", "-t", help="任务 JSON 文件路径"),
    file: str = typer.Option(..., "--file", "-f", help="生成的视频/图片文件路径"),
    notes: str = typer.Option("", "--notes", "-n", help="操作备注"),
) -> None:
    """导入手动生成结果."""
    task_path = Path(task)
    file_path = Path(file)

    if not task_path.exists():
        raise typer.BadParameter(f"任务文件不存在: {task_path}")
    if not file_path.exists():
        raise typer.BadParameter(f"媒体文件不存在: {file_path}")

    # 加载任务
    with open(task_path, "r", encoding="utf-8") as f:
        task_data = json.load(f)

    from .models import ExportTask
    export_task = ExportTask(**task_data)

    # 导入
    mp = ManualProvider()
    result = mp.import_result(export_task, file_path, notes)

    typer.echo(f"✅ 导入完成")
    typer.echo(f"  任务: {result.task_id}")
    typer.echo(f"  文件: {result.output_file}")
    typer.echo(f"  哈希: {result.output_hash[:16]}...")
    typer.echo(f"  状态: {result.status.value}")


# ---------------------------------------------------------------------------
# media process
# ---------------------------------------------------------------------------

@app.command()
def media_process(
    input_dir: str = typer.Argument(..., help="输入目录"),
    output_dir: str = typer.Option(..., "--output", "-o", help="输出目录"),
    platform: str = typer.Option("douyin", "--platform", "-p", help="目标平台"),
    aspect_ratio: str = typer.Option("9:16", "--aspect", "-a", help="画幅比例"),
    strategy: str = typer.Option("fit", "--strategy", "-s", help="缩放策略 (fit/fill/crop)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="仅分析不处理"),
) -> None:
    """批量处理媒体文件."""
    processor = MediaProcessor()

    if not processor.has_ffmpeg():
        typer.echo("⚠ FFmpeg 未找到，将仅支持图片处理。")
        typer.echo("  安装: https://ffmpeg.org/download.html")

    result = processor.process(
        input_dir=Path(input_dir),
        output_dir=Path(output_dir),
        platform_key=platform,
        aspect_ratio=aspect_ratio,
        strategy=strategy,
        dry_run=dry_run,
    )

    typer.echo(f"✅ 处理完成: {result['success']}/{result['total']} 成功")
    if result["failed"]:
        typer.echo(f"⚠ {result['failed']} 个文件失败")
    typer.echo(f"  Manifest: {result['manifest_json']}")
    typer.echo(f"  CSV: {result['manifest_csv']}")


# ---------------------------------------------------------------------------
# evaluate
# ---------------------------------------------------------------------------

@app.command()
def evaluate(
    brief: str = typer.Option(..., "--brief", "-b", help="产品 Brief YAML 路径"),
    mode: str = typer.Option("rule_based", "--mode", "-m", help="评估模式 (rule_based/manual/mock/llm)"),
    output: str = typer.Option("", "--output", "-o", help="报告输出目录"),
) -> None:
    """执行视频评估.

    支持四种模式:
    - rule_based: 基于规则自动评估（无需 API）
    - llm: 使用大模型智能评估（需配置 LLM API）
    - manual: 人工评分
    - mock: 测试用固定评分
    """
    brief_path = Path(brief)
    brief_obj = _load_brief(brief_path)

    gen = StoryboardGenerator()
    storyboard = gen.generate(brief_obj)

    if mode == "llm":
        evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
        result = evaluator.evaluate_with_llm(storyboard, brief_obj)
        typer.echo("🤖 使用 LLM (豆包) 进行智能评估...")
    else:
        eval_mode = EvaluationMode(mode)
        evaluator = VideoEvaluator(mode=eval_mode)
        result = evaluator.evaluate(storyboard, brief_obj)

    out_dir = Path(output) if output else Path.cwd() / "output" / brief_obj.project_id / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)

    rg = ReportGenerator(out_dir)
    files = rg.generate_evaluation_report(result, brief_obj)

    typer.echo(f"✅ 评估完成 — 总分: {result.total_score}/100")
    if result.requires_manual_review:
        typer.echo("⚠ 需要人工审核")
    for fmt, fpath in files.items():
        typer.echo(f"  📄 {fmt}: {fpath}")


# ---------------------------------------------------------------------------
# compare
# ---------------------------------------------------------------------------

@app.command()
def compare(
    experiment: str = typer.Option(..., "--experiment", "-e", help="实验 YAML 文件路径"),
    output: str = typer.Option("", "--output", "-o", help="报告输出目录"),
) -> None:
    """对比实验变量."""
    exp_path = Path(experiment)
    experiment_obj = load_experiment(exp_path)

    runner = ExperimentRunner(use_mock=True)
    result = runner.run(experiment_obj)

    out_dir = Path(output) if output else Path.cwd() / "output" / experiment_obj.project_id / "experiments"
    out_dir.mkdir(parents=True, exist_ok=True)

    rg = ReportGenerator(out_dir)
    files = rg.generate_experiment_report(result, experiment_obj.brief)

    rec = result.recommendation

    typer.echo(f"✅ 实验对比完成 — {len(result.variant_results)} 个变量")
    if rec:
        typer.echo(f"  推荐: {rec.get('recommended', 'N/A')}")
        if rec.get("is_tie"):
            typer.echo("  ⚠ 分数接近，建议人工复核")
        typer.echo(f"  {rec.get('reasoning', '')}")

    for fmt, fpath in files.items():
        typer.echo(f"  📄 {fmt}: {fpath}")


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------

@app.command()
def report(
    project_dir: str = typer.Option(..., "--project", "-p", help="项目目录"),
    format: str = typer.Option("html", "--format", "-f", help="报告格式 (json,md,html)"),
) -> None:
    """生成项目报告."""
    proj_path = Path(project_dir)
    if not proj_path.exists():
        raise typer.BadParameter(f"项目目录不存在: {proj_path}")

    # 尝试加载已有数据
    reports_dir = proj_path / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    typer.echo(f"✅ 报告已生成到: {reports_dir}")

    # 如果存在 manifest，输出统计
    manifest_path = proj_path / "manifest.jsonl"
    if manifest_path.exists():
        mm = ManifestManager(proj_path)
        mm.load_jsonl(manifest_path)
        stats = mm.get_statistics()
        typer.echo(f"  生成记录: {stats['total']} 条")
        typer.echo(f"  完成率: {stats.get('success_rate', 0):.0%}")

    # 如果存在 evaluation JSON，输出摘要
    eval_path = reports_dir / "evaluation.json"
    if eval_path.exists():
        with open(eval_path, "r", encoding="utf-8") as f:
            eval_data = json.load(f)
        typer.echo(f"  评估总分: {eval_data.get('total_score', 'N/A')}")


# ---------------------------------------------------------------------------
# image — Seedream 图片生成
# ---------------------------------------------------------------------------

image_app = typer.Typer(help="Seedream 参考图生成")
app.add_typer(image_app, name="image")


@image_app.command("generate")
def image_generate(
    prompt: str = typer.Option(..., "--prompt", "-p", help="图片提示词"),
    size: str = typer.Option("1080x1920", "--size", "-s", help="图片尺寸"),
    output: str = typer.Option("output/images", "--output", "-o", help="输出目录"),
    mock: bool = typer.Option(False, "--mock", help="Mock 模式（测试用）"),
) -> None:
    """生成单张参考图 (Seedream)."""
    from .image_generator import ImageGenerator

    gen = ImageGenerator(mock=mock)
    out_dir = Path(output)
    out_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    save_to = out_dir / f"seedream_{ts}.png"

    typer.echo(f"🎨 生成中... prompt={prompt[:60]}... size={size}")
    result = gen.generate(prompt=prompt, size=size, save_to=save_to)

    if result["success"]:
        typer.echo(f"✅ 图片已保存: {result['path']}")
    else:
        typer.echo(f"❌ 生成失败: {result['error']}")


@image_app.command("shots")
def image_shots(
    brief: str = typer.Option(..., "--brief", "-b", help="产品 Brief YAML 路径"),
    output: str = typer.Option("output/references", "--output", "-o", help="输出目录"),
    mock: bool = typer.Option(False, "--mock", help="Mock 模式（测试用）"),
) -> None:
    """为分镜所有镜头生成参考图 (Seedream)."""
    from .image_generator import ImageGenerator

    brief_obj = _load_brief(Path(brief))
    gen_story = StoryboardGenerator()
    storyboard = gen_story.generate(brief_obj)

    gen = ImageGenerator(mock=mock)
    out_dir = Path(output) / brief_obj.project_id

    typer.echo(f"🎬 为 {len(storyboard.shots)} 个镜头生成参考图...")
    if mock:
        typer.echo("⚠ Mock 模式（测试占位图）")

    results = gen.generate_shot_references(
        shots=storyboard.shots,
        project_id=brief_obj.project_id,
        output_dir=out_dir,
        aspect_ratio=brief_obj.aspect_ratio,
    )

    success = sum(1 for r in results if r["success"])
    failed = len(results) - success
    typer.echo(f"✅ {success}/{len(results)} 成功" + (f"，{failed} 失败" if failed else ""))

    for r in results:
        status = "✅" if r["success"] else "❌"
        typer.echo(f"  {status} {r['shot_id']}: {Path(r['path']).name if r['path'] else r['error'][:60]}")


# ---------------------------------------------------------------------------
# demo
# ---------------------------------------------------------------------------

@app.command()
def demo(
    output: str = typer.Option("output/demo", "--output", "-o", help="输出目录"),
) -> None:
    """运行完整演示流程（无需 API Key）."""
    typer.echo("=" * 60)
    typer.echo("AI 短视频生成与评估工作流 — 演示")
    typer.echo("=" * 60)

    out_dir = Path(output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. 加载示例 Brief
    typer.echo("\n📋 步骤 1: 加载产品 Brief...")
    brief_data = {
        "project_id": "serum_demo",
        "product_name": "澄光修护精华",
        "category": "护肤品",
        "product_description": "透明磨砂玻璃瓶，银色滴管，淡金色精华液",
        "target_audience": ["25-35岁都市女性", "关注熬夜后肤色和保湿体验"],
        "selling_points": ["轻盈易吸收", "使用后肌肤呈现水润光泽", "适合夜间护肤流程"],
        "platform": "douyin",
        "duration_seconds": 15,
        "aspect_ratio": "9:16",
        "visual_style": ["高级感", "极简", "动态运镜"],
        "brand_keywords": ["克制", "科技护肤", "水润"],
        "brand_colors": ["#E9E2D2", "#C7B9A5"],
        "required_elements": ["产品瓶身完整展示", "品牌名称", "核心卖点字幕"],
        "forbidden_elements": ["医疗场景", "治疗承诺"],
        "required_disclaimer": ["实际体验因人而异"],
        "risk_keywords": ["根治", "永久", "100%有效"],
    }
    brief = ProductBrief(**brief_data)
    typer.echo(f"  产品: {brief.product_name}")
    typer.echo(f"  平台: {brief.platform} | 时长: {brief.duration_seconds}s | 画幅: {brief.aspect_ratio}")

    # 2. 生成分镜
    typer.echo("\n🎬 步骤 2: 生成分镜...")
    gen = StoryboardGenerator()
    storyboard = gen.generate(brief)
    typer.echo(f"  镜头数: {len(storyboard.shots)}")
    for s in storyboard.shots:
        typer.echo(f"    {s.shot_id}: {s.start_time:.0f}s–{s.end_time:.0f}s | {s.narrative_goal[:30]}...")

    # 保存分镜报告
    rg = ReportGenerator(out_dir / "reports")
    rg.generate_storyboard_report(storyboard)

    # 3. 风格参数解析
    typer.echo("\n🎨 步骤 3: 风格参数解析...")
    parser = StyleParameterParser()
    params = parser.parse(brief.visual_style)
    typer.echo(f"  {len(params)} 个参数组已解析")
    known = parser.list_known_styles()
    typer.echo(f"  已知风格: {', '.join(known[:5])}...")

    # 4. 导出提示词（两个平台）
    typer.echo("\n📝 步骤 4: 导出提示词...")
    mp = ManualProvider()

    for prov_name, prov_class in [("kling", KlingPromptBuilder), ("jimeng", JimengPromptBuilder)]:
        builder = prov_class()
        prov_dir = out_dir / "prompts" / prov_name
        mp.set_export_dir(prov_dir)

        for i, shot in enumerate(storyboard.shots):
            positive, negative = builder.build_all(shot, brief.aspect_ratio, shot_index=i)
            shot.positive_prompt = positive
            shot.negative_prompt = negative
            mp.export_task(shot, brief.project_id, brief.aspect_ratio,
                           model_name=f"{prov_name}-demo")
        task_count = len(list(prov_dir.glob("*.json")))
        typer.echo(f"  {prov_name}: {task_count} 个任务 → {prov_dir}")

    # 5. 模拟生成
    typer.echo("\n🔧 步骤 5: 模拟生成记录...")
    mock = MockProvider()
    mm = ManifestManager(out_dir)
    for shot in storyboard.shots:
        task = mock.export_task(shot, brief.project_id, brief.aspect_ratio, model_name="mock-v1")
        record = mock.submit_task(task)
        mm.add_record(record)
    mm.save_jsonl()
    mm.save_csv()
    typer.echo(f"  {mm.count()} 条生成记录")
    stats = mm.get_statistics()
    typer.echo(f"  完成率: {stats.get('success_rate', 0):.0%}")

    # 6. 规则评估
    typer.echo("\n📊 步骤 6: 执行规则评估...")
    evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
    eval_result = evaluator.evaluate(storyboard, brief)
    typer.echo(f"  总分: {eval_result.total_score}/100")
    dims = [
        ("品牌一致性", eval_result.brand_consistency.score),
        ("产品还原度", eval_result.product_fidelity.score),
        ("运动自然度", eval_result.motion_naturalness.score),
        ("卖点清晰度", eval_result.selling_point_clarity.score),
        ("宣传安全性", eval_result.promotion_safety.score),
    ]
    for name, score in dims:
        bar = "█" * int(score / 10) + "░" * (10 - int(score / 10))
        typer.echo(f"  {name}: {score:.0f} {bar}")

    rg.generate_evaluation_report(eval_result, brief)

    # 7. 实验对比
    typer.echo("\n🔬 步骤 7: 实验对比（两个模拟变量）...")
    experiment = Experiment(
        project_id=brief.project_id,
        description="Demo 实验：对比不同运镜风格",
        brief=brief,
        variants=[
            VariantConfig(
                name="方案A-动态运镜",
                description="使用推进和环绕运镜",
                camera_movement="推进",
                movement_speed="medium",
                provider="mock",
            ),
            VariantConfig(
                name="方案B-静态高级感",
                description="使用静态镜头+特写",
                camera_movement="静态",
                shot_size="特写",
                provider="mock",
            ),
        ],
    )

    runner = ExperimentRunner(use_mock=True)
    exp_result = runner.run(experiment)

    rec = exp_result.recommendation
    typer.echo(f"  实验: {exp_result.experiment_id}")
    for r in exp_result.rankings:
        typer.echo(f"  #{r['rank']} {r['variant_name']}: {r['total_score']:.1f}分")
    if rec:
        typer.echo(f"  推荐: {rec.get('recommended', 'N/A')}")
        typer.echo(f"  {rec.get('reasoning', '')}")

    rg.generate_experiment_report(exp_result, brief)

    # 8. 风险检查
    typer.echo("\n🛡 步骤 8: 风险检查...")
    risk = RiskChecker()
    all_text = " ".join(s.positive_prompt + s.text_overlay for s in storyboard.shots)
    risk_result = risk.check_text(all_text)
    typer.echo(f"  高风险: {len(risk_result['high_risk_hits'])} 项")
    typer.echo(f"  中风险: {len(risk_result['medium_risk_hits'])} 项")
    if risk.requires_manual_review(risk_result):
        typer.echo("  ⚠ 建议人工审核")

    # 输出目录结构
    typer.echo(f"\n📁 输出目录结构:")
    _print_dir_tree(out_dir)

    typer.echo(f"\n{'=' * 60}")
    typer.echo("✨ Demo 完成！")
    typer.echo(f"  输出目录: {out_dir}")
    typer.echo(f"  HTML 报告: {out_dir / 'reports' / 'evaluation.html'}")
    typer.echo(f"  HTML 实验: {out_dir / 'reports' / 'experiment.html'}")
    typer.echo(f"{'=' * 60}")


def _print_dir_tree(path: Path, prefix: str = "", max_depth: int = 3) -> None:
    """打印目录树."""
    if max_depth <= 0:
        return
    items = sorted(path.iterdir())
    for i, item in enumerate(items):
        is_last = i == len(items) - 1
        connector = "└── " if is_last else "├── "
        typer.echo(f"  {prefix}{connector}{item.name}")
        if item.is_dir() and max_depth > 1:
            ext_prefix = "    " if is_last else "│   "
            _print_dir_tree(item, prefix + ext_prefix, max_depth - 1)


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def main() -> None:
    app()


if __name__ == "__main__":
    main()
