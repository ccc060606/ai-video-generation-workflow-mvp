"""Pydantic v2 数据模型定义."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# 枚举
# ---------------------------------------------------------------------------

class ShotSize(str, Enum):
    EXTREME_CLOSEUP = "极特写"
    CLOSEUP = "特写"
    MEDIUM_CLOSEUP = "中近景"
    MEDIUM = "中景"
    MEDIUM_FULL = "中全景"
    FULL = "全景"
    LONG = "远景"
    EXTREME_LONG = "极远景"


class CameraMovement(str, Enum):
    STATIC = "静态"
    PAN = "横移"
    TILT = "俯仰"
    PUSH_IN = "推进"
    PULL_OUT = "拉远"
    PEDESTAL_UP = "升降-上"
    PEDESTAL_DOWN = "升降-下"
    ORBIT = "环绕"
    FOLLOW = "跟随"
    ZOOM_IN = "变焦-推进"
    ZOOM_OUT = "变焦-拉远"


class MovementDirection(str, Enum):
    LEFT_TO_RIGHT = "左到右"
    RIGHT_TO_LEFT = "右到左"
    BOTTOM_TO_TOP = "下到上"
    TOP_TO_BOTTOM = "上到下"
    FORWARD = "前向"
    BACKWARD = "后向"
    CLOCKWISE = "顺时针"
    COUNTERCLOCKWISE = "逆时针"


class MovementSpeed(str, Enum):
    SLOW = "slow"
    MEDIUM = "medium"
    FAST = "fast"


class Easing(str, Enum):
    LINEAR = "linear"
    EASE_IN = "ease-in"
    EASE_OUT = "ease-out"
    EASE_IN_OUT = "ease-in-out"


class Transition(str, Enum):
    CUT = "硬切"
    DISSOLVE = "叠化"
    FADE_IN = "淡入"
    FADE_OUT = "淡出"
    WIPE = "划像"
    ZOOM_TRANSITION = "变焦过渡"


class GenerationStatus(str, Enum):
    PENDING = "pending"
    EXPORTED = "exported"
    SUBMITTED = "submitted"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    IMPORTED = "imported"


class ProviderType(str, Enum):
    MANUAL = "manual"
    KLING = "kling"
    JIMENG = "jimeng"
    MOCK = "mock"


class EvaluationMode(str, Enum):
    RULE_BASED = "rule_based"
    MANUAL = "manual"
    MULTIMODAL = "multimodal_adapter"
    MOCK = "mock"


class ResizeStrategy(str, Enum):
    FIT = "fit"
    FILL = "fill"
    CROP = "crop"


# ---------------------------------------------------------------------------
# 平台配置
# ---------------------------------------------------------------------------

class PlatformResolution(BaseModel):
    width: int
    height: int


class PlatformInfo(BaseModel):
    key: str
    name: str
    aspect_ratios: list[str] = Field(default_factory=list)
    resolutions: dict[str, PlatformResolution] = Field(default_factory=dict)
    max_duration: Optional[int] = None
    supported_formats: list[str] = Field(default_factory=lambda: ["mp4"])
    notes: str = ""

    def get_resolution(self, aspect_ratio: str) -> PlatformResolution:
        """根据画幅比例获取分辨率."""
        if aspect_ratio in self.resolutions:
            return self.resolutions[aspect_ratio]
        # 回退：尝试解析 aspect_ratio
        parts = aspect_ratio.split(":")
        if len(parts) == 2:
            w, h = int(parts[0]), int(parts[1])
            if w == 9 and h == 16:
                return PlatformResolution(width=1080, height=1920)
            if w == 16 and h == 9:
                return PlatformResolution(width=1920, height=1080)
            if w == 3 and h == 4:
                return PlatformResolution(width=1080, height=1440)
        return PlatformResolution(width=1920, height=1080)


# ---------------------------------------------------------------------------
# 产品 Brief
# ---------------------------------------------------------------------------

class ProductBrief(BaseModel):
    """产品信息输入."""
    project_id: str = Field(..., description="项目唯一标识")
    product_name: str = Field(..., description="产品名称")
    category: str = Field(default="", description="产品类别")
    product_description: str = Field(default="", description="产品外观和功能描述")
    target_audience: list[str] = Field(default_factory=list, description="目标人群")
    selling_points: list[str] = Field(default_factory=list, description="核心卖点")
    platform: str = Field(default="douyin", description="发布平台")
    duration_seconds: int = Field(default=15, ge=1, le=300, description="视频时长（秒）")
    aspect_ratio: str = Field(default="9:16", description="画幅比例")
    visual_style: list[str] = Field(default_factory=list, description="视觉风格关键词")
    brand_keywords: list[str] = Field(default_factory=list, description="品牌关键词")
    brand_colors: list[str] = Field(default_factory=list, description="品牌色（HEX）")
    required_elements: list[str] = Field(default_factory=list, description="必须出现的元素")
    forbidden_elements: list[str] = Field(default_factory=list, description="禁止出现的元素")
    required_disclaimer: list[str] = Field(default_factory=list, description="必须包含的免责声明")
    risk_keywords: list[str] = Field(default_factory=list, description="需规避的风险词")
    reference_assets: list[str] = Field(default_factory=list, description="参考素材路径")
    output_language: str = Field(default="zh", description="输出语言")

    @field_validator("brand_colors")
    @classmethod
    def validate_hex_colors(cls, v: list[str]) -> list[str]:
        for color in v:
            if not color.startswith("#") or len(color) not in (4, 7):
                raise ValueError(f"无效的 HEX 颜色: {color}，应为 #RRGGBB 格式")
        return v


# ---------------------------------------------------------------------------
# 镜头（Shot）
# ---------------------------------------------------------------------------

class Shot(BaseModel):
    """单个镜头定义."""
    shot_id: str = Field(default_factory=lambda: f"shot_{uuid.uuid4().hex[:8]}")
    start_time: float = Field(..., description="开始时间（秒）")
    end_time: float = Field(..., description="结束时间（秒）")
    duration: float = Field(..., description="时长（秒）")

    # 叙事
    narrative_goal: str = Field(default="", description="叙事目标")
    selling_point: str = Field(default="", description="关联卖点")
    subject: str = Field(default="", description="主体")
    scene: str = Field(default="", description="场景")
    action: str = Field(default="", description="动作")

    # 拍摄参数
    shot_size: str = Field(default="中景", description="景别")
    camera_angle: str = Field(default="平视", description="镜头角度")
    camera_movement: str = Field(default="静态", description="运镜方式")
    movement_direction: str = Field(default="", description="运镜方向")
    movement_speed: str = Field(default="", description="运镜速度")
    camera_path: str = Field(default="", description="运镜路径")
    lens_mm: str = Field(default="", description="镜头焦距（mm）")
    depth_of_field: str = Field(default="", description="景深")

    # 视觉
    lighting: str = Field(default="", description="光线")
    color_palette: str = Field(default="", description="色彩")
    composition: str = Field(default="", description="构图")
    texture: str = Field(default="", description="材质")
    rhythm: str = Field(default="", description="节奏")

    # 过渡与音频
    transition: str = Field(default="硬切", description="转场")
    text_overlay: str = Field(default="", description="字幕/文字叠加")
    voiceover: str = Field(default="", description="旁白")
    sound_effect: str = Field(default="", description="音效")
    music_mood: str = Field(default="", description="音乐情绪")

    # AI 生成
    positive_prompt: str = Field(default="", description="正向提示词")
    negative_prompt: str = Field(default="", description="负面提示词")
    generation_parameters: dict[str, Any] = Field(default_factory=dict, description="生成参数")

    @model_validator(mode="after")
    def compute_duration(self) -> "Shot":
        self.duration = self.end_time - self.start_time
        return self


# ---------------------------------------------------------------------------
# 分镜（Storyboard）
# ---------------------------------------------------------------------------

class Storyboard(BaseModel):
    """完整分镜."""
    project_id: str
    duration_seconds: float
    aspect_ratio: str
    shots: list[Shot] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def validate_completeness(self) -> list[str]:
        """验证分镜完整性，返回问题列表."""
        issues: list[str] = []

        if not self.shots:
            issues.append("分镜不包含任何镜头")
            return issues

        # 排序镜头
        sorted_shots = sorted(self.shots, key=lambda s: s.start_time)

        # 检查总时长
        total = sum(s.duration for s in self.shots)
        if abs(total - self.duration_seconds) > 0.01:
            issues.append(f"镜头总时长 {total}s 与目标时长 {self.duration_seconds}s 不一致")

        # 检查覆盖
        cursor = 0.0
        for shot in sorted_shots:
            if abs(shot.start_time - cursor) > 0.01:
                issues.append(
                    f"镜头 {shot.shot_id} 开始时间 {shot.start_time}s，"
                    f"期望 {cursor}s（存在空档或重叠）"
                )
            cursor = shot.end_time

        if abs(cursor - self.duration_seconds) > 0.01:
            issues.append(f"最后镜头结束于 {cursor}s，与目标时长 {self.duration_seconds}s 不一致")

        # 检查重叠
        for i, s1 in enumerate(sorted_shots):
            for j, s2 in enumerate(sorted_shots):
                if i >= j:
                    continue
                if s1.end_time > s2.start_time:
                    issues.append(f"镜头 {s1.shot_id} 与 {s2.shot_id} 时间重叠")

        return issues


# ---------------------------------------------------------------------------
# 评估结果
# ---------------------------------------------------------------------------

class EvaluationCriterion(BaseModel):
    """单项评估."""
    score: float = Field(ge=0, le=100)
    evidence: list[str] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)
    severity: str = Field(default="info")
    suggestions: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.8, ge=0, le=1)


class EvaluationResult(BaseModel):
    """完整评估结果."""
    project_id: str
    run_id: str = ""
    shot_id: str = ""
    mode: EvaluationMode = EvaluationMode.RULE_BASED
    brand_consistency: EvaluationCriterion = Field(default_factory=EvaluationCriterion)
    product_fidelity: EvaluationCriterion = Field(default_factory=EvaluationCriterion)
    motion_naturalness: EvaluationCriterion = Field(default_factory=EvaluationCriterion)
    selling_point_clarity: EvaluationCriterion = Field(default_factory=EvaluationCriterion)
    promotion_safety: EvaluationCriterion = Field(default_factory=EvaluationCriterion)
    total_score: float = 0.0
    requires_manual_review: bool = False
    reviewer_notes: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def compute_total(self, weights: dict[str, float]) -> float:
        """按权重计算总分."""
        scores = {
            "brand_consistency": self.brand_consistency.score,
            "product_fidelity": self.product_fidelity.score,
            "motion_naturalness": self.motion_naturalness.score,
            "selling_point_clarity": self.selling_point_clarity.score,
            "promotion_safety": self.promotion_safety.score,
        }
        total = sum(scores[k] * weights.get(k, 0.2) for k in scores)
        self.total_score = round(total, 1)
        return self.total_score


# ---------------------------------------------------------------------------
# 生成记录
# ---------------------------------------------------------------------------

class GenerationRecord(BaseModel):
    """一次生成的完整记录."""
    project_id: str
    experiment_id: str = ""
    run_id: str = Field(default_factory=lambda: f"run_{uuid.uuid4().hex[:12]}")
    shot_id: str = ""
    provider: str
    provider_version: str = ""
    model_name: str = ""
    creation_time: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    positive_prompt: str = ""
    negative_prompt: str = ""
    normalized_parameters: dict[str, Any] = Field(default_factory=dict)
    raw_parameters: dict[str, Any] = Field(default_factory=dict)
    random_seed: Optional[int] = None
    input_asset_hashes: dict[str, str] = Field(default_factory=dict)
    output_file: str = ""
    output_hash: str = ""
    generation_status: GenerationStatus = GenerationStatus.PENDING
    generation_duration: Optional[float] = None
    operator_notes: str = ""
    error_message: str = ""
    evaluation_scores: dict[str, float] = Field(default_factory=dict)

    @staticmethod
    def hash_file(filepath: Path) -> str:
        """计算文件 SHA-256."""
        if not filepath.exists():
            return ""
        sha = hashlib.sha256()
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha.update(chunk)
        return sha.hexdigest()


# ---------------------------------------------------------------------------
# 实验
# ---------------------------------------------------------------------------

class VariantConfig(BaseModel):
    """实验变量配置."""
    name: str = Field(..., description="变量名称")
    description: str = ""
    prompt_overrides: dict[str, str] = Field(default_factory=dict)
    negative_prompt_overrides: dict[str, str] = Field(default_factory=dict)
    camera_movement: Optional[str] = None
    movement_speed: Optional[str] = None
    shot_size: Optional[str] = None
    seed: Optional[int] = None
    model_name: str = ""
    provider: str = ""
    media_params: dict[str, Any] = Field(default_factory=dict)


class Experiment(BaseModel):
    """实验定义."""
    experiment_id: str = Field(default_factory=lambda: f"exp_{uuid.uuid4().hex[:8]}")
    project_id: str
    description: str = ""
    brief: ProductBrief
    variants: list[VariantConfig] = Field(..., min_length=1)
    evaluation_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "brand_consistency": 0.20,
            "product_fidelity": 0.25,
            "motion_naturalness": 0.20,
            "selling_point_clarity": 0.20,
            "promotion_safety": 0.15,
        }
    )
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class VariantResult(BaseModel):
    """单个实验变量的结果."""
    variant_name: str
    run_id: str
    evaluation: EvaluationResult
    generation_records: list[GenerationRecord] = Field(default_factory=list)
    total_score: float = 0.0

    def compute_score(self, weights: dict[str, float]) -> float:
        self.total_score = self.evaluation.compute_total(weights)
        return self.total_score


class ExperimentResult(BaseModel):
    """完整实验结果."""
    experiment_id: str
    project_id: str
    variant_results: list[VariantResult] = Field(default_factory=list)
    rankings: list[dict[str, Any]] = Field(default_factory=list)
    recommendation: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


# ---------------------------------------------------------------------------
# 导出任务包
# ---------------------------------------------------------------------------

class ExportTask(BaseModel):
    """导出给人工生成的任务包."""
    task_id: str = Field(default_factory=lambda: f"task_{uuid.uuid4().hex[:8]}")
    project_id: str
    shot_id: str
    provider: str
    model_name: str = ""
    provider_version: str = ""
    positive_prompt: str
    negative_prompt: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    aspect_ratio: str = "9:16"
    duration_seconds: float = 3.0
    exported_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    notes: str = ""


class ImportResult(BaseModel):
    """人工导入结果."""
    task_id: str
    output_file: str
    output_hash: str = ""
    generation_duration: Optional[float] = None
    operator_notes: str = ""
    status: GenerationStatus = GenerationStatus.IMPORTED
    error_message: str = ""
    imported_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
