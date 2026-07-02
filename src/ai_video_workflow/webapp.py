"""AI 短视频工作流 — AI 搜索 + 分镜生成 + 评估 + 风险检查.

产品数据全局共享：搜索到的产品在所有页面间保持一致。
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import ConfigLoader
from .evaluator import EvaluationMode, VideoEvaluator
from .models import (
    EvaluationMode,
    ProductBrief,
)
from .prompt_builder import JimengPromptBuilder, KlingPromptBuilder
from .risk import RiskChecker
from .storyboard import StoryboardGenerator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 模板
# ---------------------------------------------------------------------------

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


def render_template(name: str, **kwargs: Any) -> str:
    from jinja2 import Environment, FileSystemLoader
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))
    return env.get_template(name).render(**kwargs)


# ---------------------------------------------------------------------------
# 全局产品记忆 — 搜索一次，全页面共享
# ---------------------------------------------------------------------------

_current_product: dict[str, Any] = {}


def _get_current_product() -> dict[str, Any]:
    return _current_product


def _set_current_product(data: dict[str, Any]) -> None:
    global _current_product
    _current_product = {
        "product_name": data.get("name") or data.get("product_name", ""),
        "category": data.get("category", ""),
        "product_description": data.get("description") or data.get("product_description", ""),
        "target_audience": data.get("target_audience", ""),
        "selling_points": data.get("selling_points", ""),
        "brand_keywords": data.get("brand_keywords", ""),
        "brand_colors": data.get("brand_colors", ""),
        "visual_style": data.get("suggested_visual") or data.get("visual_style", ""),
        "forbidden_elements": data.get("forbidden_elements") or data.get("forbidden", ""),
        "required_disclaimer": data.get("required_disclaimer") or data.get("disclaimer", ""),
        "risk_keywords": data.get("risk_keywords") or data.get("risks", ""),
        "platform": data.get("platform", "douyin"),
        "brand": data.get("brand", ""),
    }


# ---------------------------------------------------------------------------
# FastAPI
# ---------------------------------------------------------------------------

app = FastAPI(title="AI 短视频提示词工作流", version="0.4.0", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# LLM 客户端
# ---------------------------------------------------------------------------

def _get_llm():
    from .llm import LLMClient
    return LLMClient()


# ---------------------------------------------------------------------------
# AI 产品搜索
# ---------------------------------------------------------------------------

def _search_product(query: str) -> dict[str, Any]:
    """用 AI 搜索产品信息 — 返回品牌下多个产品变体（不同型号/容量）."""
    llm = _get_llm()
    if not llm.is_configured:
        return {"success": False, "products": [], "query": query,
                "suggestion": "LLM API 未配置，请到设置页面配置 API Key"}

    prompt = f"""搜索「{query}」的产品信息。如果是品牌名（如"欧莱雅"、"兰蔻"、"Apple"），列出该品牌下 3-6 个热门在售产品（不同型号/容量各一条），覆盖该品牌主流产品线。
如果是具体产品名，返回该产品及其不同容量/型号的变体。每条产品必须包含完整字段，品牌色用真实品牌色HEX值。品类覆盖：护肤、美妆、数码、家电、食品饮料、母婴、家居、服饰、运动户外等。"""
    system = """你是电商产品数据库助手。返回严格JSON数组（不要markdown包裹）：
{"products":[
  {"name":"产品全名（含容量/型号）","brand":"品牌","category":"类别","description":"外观描述20字","spec":"规格容量","target_audience":"目标人群","selling_points":"卖点逗号分隔","brand_keywords":"品牌关键词逗号分隔","brand_colors":"品牌色HEX逗号分隔","suggested_visual":"视觉风格","forbidden_elements":"禁止元素","required_disclaimer":"免责声明","risk_keywords":"风险词"}
]}"""
    try:
        r = llm.chat_json(prompt=prompt, system_prompt=system,
                          temperature=0.3, timeout=45, max_tokens=2000)
        if r["success"] and r["data"]:
            products = r["data"].get("products", [])
            if not products and isinstance(r["data"], dict):
                # 兼容单产品返回
                products = [r["data"]]
            for p in products:
                p.setdefault("name", query)
            if products:
                _set_current_product(products[0])
            return {"success": True, "products": products, "query": query}
        logger.warning("AI 搜索失败: %s", r.get("error", ""))
        return {"success": True, "products": [], "query": query,
                "suggestion": f"未找到「{query}」，请尝试更具体的关键词"}
    except Exception as e:
        logger.warning("AI 搜索异常: %s", e)
        return {"success": True, "products": [], "query": query,
                "suggestion": f"搜索「{query}」时出错，请重试或手动填写"}



# ---------------------------------------------------------------------------
# API: 产品搜索
# ---------------------------------------------------------------------------

@app.post("/api/product/search")
def api_product_search(query: str = Form(""), url: str = Form("")):
    """搜索产品 — AI 智能搜索."""
    results: list[dict[str, Any]] = []
    q = query.strip()

    if url:
        # URL 提取也用 AI
        llm = _get_llm()
        try:
            r = llm.chat_json(
                prompt=f"从这个网址推断产品信息：{url}",
                system_prompt="返回JSON：{\"name\":\"\",\"brand\":\"\",\"category\":\"\",\"description\":\"\",\"selling_points\":\"\",\"brand_keywords\":\"\",\"brand_colors\":\"\",\"suggested_visual\":\"\"}",
                temperature=0.3, timeout=45, max_tokens=600)
            if r["success"] and r["data"]:
                r["data"]["source"] = "url"
                results.append(r["data"])
        except Exception:
            pass

    if q:
        resp = _search_product(q)
        results = resp.get("products", [])
        if not results and not url:
            return resp

    if results:
        _set_current_product(results[0])

    return {"success": True, "products": results, "query": query}


# ---------------------------------------------------------------------------
# API: 产品分类（精简版，仅用于快速选择）
# ---------------------------------------------------------------------------

@app.get("/api/product/categories")
def api_product_categories():
    """返回热门产品快速选择列表."""
    hot_products = [
        {"name": "珀莱雅双抗精华", "brand": "珀莱雅", "category": "护肤品",
         "selling_points": "抗糖抗氧化,提亮肤色,改善暗沉", "brand_keywords": "科学护肤,年轻,活力",
         "brand_colors": "#FF6B35,#FF8C42", "visual_style": "科技感,活力",
         "forbidden": "医疗场景,治疗承诺", "disclaimer": "实际效果因人而异", "risks": "根治,永久,100%有效"},
        {"name": "雅诗兰黛小棕瓶", "brand": "雅诗兰黛", "category": "护肤品",
         "selling_points": "夜间修护,淡化细纹,提亮肤色", "brand_keywords": "奢华,经典,专业",
         "brand_colors": "#4A2C2A,#C9A96E", "visual_style": "高级感,奢华",
         "forbidden": "医疗场景,治疗承诺", "disclaimer": "实际效果因人而异", "risks": "根治,永久,100%有效"},
        {"name": "谷雨淡斑瓶精华", "brand": "谷雨", "category": "护肤品",
         "selling_points": "淡斑美白,抑制黑色素,温和不刺激", "brand_keywords": "东方草本,温和,科技护肤",
         "brand_colors": "#F5F0E8,#C9A96E", "visual_style": "高级感,柔和,东方美学",
         "forbidden": "医疗场景,治疗承诺", "disclaimer": "实际效果因人而异", "risks": "根治,永久,100%有效,特效"},
        {"name": "花西子空气蜜粉", "brand": "花西子", "category": "美妆",
         "selling_points": "轻薄透气,控油定妆,隐形毛孔", "brand_keywords": "东方美学,国风,精致",
         "brand_colors": "#D4A0A0,#F5E6E0", "visual_style": "东方美学,国风,柔美",
         "forbidden": "医疗场景,治疗承诺", "disclaimer": "实际效果因人而异", "risks": "根治,永久"},
        {"name": "AirPods Pro", "brand": "Apple", "category": "数码",
         "selling_points": "主动降噪,空间音频,通透模式", "brand_keywords": "简约,创新,高端",
         "brand_colors": "#FFFFFF,#F5F5F7", "visual_style": "极简,科技感",
         "forbidden": "虚假宣传", "disclaimer": "", "risks": "最好,第一,唯一"},
    ]
    return {"categories": {"热门产品": {"icon": "🔥", "products": hot_products}},
            "style_templates": [
                {"name": "高级感+极简", "styles": "高级感,极简", "desc": "护肤/美妆/奢侈品"},
                {"name": "动态运镜+科技感", "styles": "动态运镜,科技感", "desc": "数码/3C"},
                {"name": "温暖+自然", "styles": "温暖,自然", "desc": "食品/家居/母婴"},
                {"name": "国风+东方美学", "styles": "东方美学,柔和", "desc": "国货/文创/茶品"},
            ]}


# ---------------------------------------------------------------------------
# API: 全局产品记忆
# ---------------------------------------------------------------------------

@app.get("/api/product/current")
def api_get_current_product():
    """获取当前共享的产品数据."""
    return {"product": _get_current_product()}


@app.post("/api/product/current")
def api_set_current_product(
    product_name: str = Form(""),
    category: str = Form(""),
    product_description: str = Form(""),
    target_audience: str = Form(""),
    selling_points: str = Form(""),
    brand_keywords: str = Form(""),
    brand_colors: str = Form(""),
    visual_style: str = Form(""),
    forbidden_elements: str = Form(""),
    required_disclaimer: str = Form(""),
    risk_keywords: str = Form(""),
    platform: str = Form("douyin"),
):
    """手动设置当前产品."""
    _set_current_product({
        "name": product_name, "category": category,
        "description": product_description, "target_audience": target_audience,
        "selling_points": selling_points, "brand_keywords": brand_keywords,
        "brand_colors": brand_colors, "suggested_visual": visual_style,
        "forbidden_elements": forbidden_elements,
        "required_disclaimer": required_disclaimer, "risk_keywords": risk_keywords,
        "platform": platform,
    })
    return {"success": True, "product": _get_current_product()}


# ---------------------------------------------------------------------------
# 页面路由
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def dashboard():
    return render_template("dashboard.html", title="AI 短视频提示词工作流")


@app.get("/storyboard", response_class=HTMLResponse)
def storyboard_page():
    return render_template("storyboard.html", title="分镜生成",
                           current=_get_current_product())


@app.get("/risk", response_class=HTMLResponse)
def risk_page():
    return render_template("risk.html", title="风险检查",
                           current=_get_current_product())


@app.get("/settings", response_class=HTMLResponse)
def settings_page():
    return render_template("settings.html", title="API 配置")


# ---------------------------------------------------------------------------
# API: 分镜生成
# ---------------------------------------------------------------------------

@app.post("/api/storyboard/generate")
def api_storyboard_generate(
    product_name: str = Form(""),
    category: str = Form(""),
    product_description: str = Form(""),
    target_audience: str = Form(""),
    selling_points: str = Form(""),
    platform: str = Form("douyin"),
    duration: int = Form(15),
    aspect_ratio: str = Form("9:16"),
    visual_style: str = Form(""),
    brand_keywords: str = Form(""),
    brand_colors: str = Form(""),
    required_elements: str = Form("产品瓶身完整展示,品牌名称,核心卖点字幕"),
    forbidden_elements: str = Form(""),
    required_disclaimer: str = Form(""),
    risk_keywords: str = Form(""),
):
    # 保存当前产品到全局记忆
    _set_current_product({
        "name": product_name, "category": category,
        "description": product_description, "target_audience": target_audience,
        "selling_points": selling_points, "brand_keywords": brand_keywords,
        "brand_colors": brand_colors, "suggested_visual": visual_style,
        "forbidden_elements": forbidden_elements,
        "required_disclaimer": required_disclaimer, "risk_keywords": risk_keywords,
        "platform": platform,
    })

    brief = ProductBrief(
        project_id=f"web_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
        product_name=product_name,
        category=category,
        product_description=product_description,
        target_audience=[x.strip() for x in target_audience.split(",") if x.strip()],
        selling_points=[x.strip() for x in selling_points.split(",") if x.strip()],
        platform=platform, duration_seconds=duration, aspect_ratio=aspect_ratio,
        visual_style=[x.strip() for x in visual_style.split(",") if x.strip()],
        brand_keywords=[x.strip() for x in brand_keywords.split(",") if x.strip()],
        brand_colors=[x.strip() for x in brand_colors.split(",") if x.strip()],
        required_elements=[x.strip() for x in required_elements.split(",") if x.strip()],
        forbidden_elements=[x.strip() for x in forbidden_elements.split(",") if x.strip()],
        required_disclaimer=[x.strip() for x in required_disclaimer.split(",") if x.strip()],
        risk_keywords=[x.strip() for x in risk_keywords.split(",") if x.strip()],
    )

    gen = StoryboardGenerator()
    storyboard = gen.generate(brief)

    kling_b = KlingPromptBuilder()
    jimeng_b = JimengPromptBuilder()
    shots_data = []
    for i, shot in enumerate(storyboard.shots):
        k_pos, k_neg = kling_b.build_all(shot, aspect_ratio, shot_index=i)
        j_pos, j_neg = jimeng_b.build_all(shot, aspect_ratio, shot_index=i)
        shots_data.append({
            "shot_id": shot.shot_id,
            "start": shot.start_time, "end": shot.end_time, "duration": shot.duration,
            "narrative_goal": shot.narrative_goal,
            "subject": shot.subject, "scene": shot.scene, "action": shot.action,
            "shot_size": shot.shot_size,
            "camera_movement": shot.camera_movement,
            "movement_direction": shot.movement_direction,
            "lighting": shot.lighting, "color_palette": shot.color_palette,
            "text_overlay": shot.text_overlay,
            "kling_positive": k_pos, "kling_negative": k_neg,
            "jimeng_positive": j_pos, "jimeng_negative": j_neg,
        })

    evaluator = VideoEvaluator(mode=EvaluationMode.RULE_BASED)
    eval_result = evaluator.evaluate(storyboard, brief)

    return {
        "shots": shots_data,
        "project_id": brief.project_id,
        "duration": brief.duration_seconds,
        "aspect_ratio": brief.aspect_ratio,
        "evaluation": {
            "total_score": eval_result.total_score,
            "brand_consistency": eval_result.brand_consistency.score,
            "product_fidelity": eval_result.product_fidelity.score,
            "motion_naturalness": eval_result.motion_naturalness.score,
            "selling_point_clarity": eval_result.selling_point_clarity.score,
            "promotion_safety": eval_result.promotion_safety.score,
            "requires_review": eval_result.requires_manual_review,
            "evidence": eval_result.brand_consistency.evidence,
            "problems": eval_result.promotion_safety.problems,
            "suggestions": eval_result.promotion_safety.suggestions,
        },
    }


# ---------------------------------------------------------------------------
# API: 风险检查
# ---------------------------------------------------------------------------

@app.post("/api/risk/check")
def api_risk_check(text: str = Form("")):
    checker = RiskChecker()
    result = checker.check_text(text)
    return {
        "has_risk": result["has_risk"],
        "high_risk_hits": result["high_risk_hits"],
        "medium_risk_hits": result["medium_risk_hits"],
        "total_hits": result["total_hits"],
        "requires_manual_review": checker.requires_manual_review(result),
    }


# ---------------------------------------------------------------------------
# API 配置
# ---------------------------------------------------------------------------

def _read_env_file() -> dict[str, str]:
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    result: dict[str, str] = {}
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    result[k.strip()] = v.strip().strip('"').strip("'")
    return result


def _write_env_file(updates: dict[str, str]) -> None:
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if not env_path.exists():
        env_path.write_text("# AI Video Workflow\n", encoding="utf-8")
    lines = env_path.read_text(encoding="utf-8").splitlines(keepends=True)
    updated_keys: set[str] = set()
    new_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k in updates:
                new_lines.append(f"{k}={updates[k]}\n")
                updated_keys.add(k)
                continue
        new_lines.append(line)
    for k, v in updates.items():
        if k not in updated_keys:
            new_lines.append(f"{k}={v}\n")
    env_path.write_text("".join(new_lines), encoding="utf-8")


@app.get("/api/settings")
def api_get_settings():
    env = _read_env_file()
    return {
        "llm_api_key": _mask(env.get("LLM_API_KEY", "")),
        "llm_api_base": env.get("LLM_API_BASE", "https://api.deepseek.com"),
        "llm_model": env.get("LLM_MODEL", "deepseek-chat"),
        "llm_has_key": bool(env.get("LLM_API_KEY", "")),
    }


def _mask(key: str) -> str:
    if len(key) <= 12:
        return key[:4] + "****" if len(key) > 4 else "****"
    return key[:8] + "****" + key[-4:]


@app.post("/api/settings")
def api_update_settings(
    llm_api_key: str = Form(""),
    llm_api_base: str = Form(""),
    llm_model: str = Form(""),
):
    updates: dict[str, str] = {}
    if llm_api_key and llm_api_key != "***KEEP***":
        updates["LLM_API_KEY"] = llm_api_key
    if llm_api_base:
        updates["LLM_API_BASE"] = llm_api_base
    if llm_model:
        updates["LLM_MODEL"] = llm_model
    try:
        _write_env_file(updates)
        from .llm import reset_llm_client
        reset_llm_client()
        return {"success": True, "message": "配置已保存"}
    except Exception as e:
        return {"success": False, "message": str(e)}


# ---------------------------------------------------------------------------
# 启动
# ---------------------------------------------------------------------------

def main():
    import uvicorn
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    print("=" * 50)
    print("AI 短视频提示词工作流 — Web 可视化")
    print("   AI 搜索 -> 分镜 -> 提示词 -> 评估 -> 风险检查")
    print("   打开浏览器访问: http://127.0.0.1:8000")
    print("=" * 50)
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
