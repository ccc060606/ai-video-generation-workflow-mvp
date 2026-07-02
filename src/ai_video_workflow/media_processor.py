"""媒体批处理模块.

使用 FFmpeg/ffprobe 进行视频和图片的批量处理。
所有 FFmpeg 调用使用 subprocess 参数列表，shell=False。
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .config import ConfigLoader
from .models import PlatformInfo, PlatformResolution


# 支持的媒体格式
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
SUPPORTED_EXTENSIONS = VIDEO_EXTENSIONS | IMAGE_EXTENSIONS


class MediaProcessor:
    """媒体批处理器.

    功能：
    - 扫描媒体文件
    - 统一重命名
    - 使用 ffprobe 读取媒体信息
    - 根据平台转换尺寸和画幅
    - 视频转码 (H.264 + AAC)
    - 图片压缩
    - 生成 manifest
    """

    def __init__(self) -> None:
        self._ffmpeg: Optional[str] = None
        self._ffprobe: Optional[str] = None

    # ------------------------------------------------------------------
    # 工具检测
    # ------------------------------------------------------------------

    def find_ffmpeg(self) -> str:
        """查找 FFmpeg 可执行文件路径."""
        if self._ffmpeg:
            return self._ffmpeg

        # 常见路径（Windows）
        candidates = [
            "ffmpeg",
            "ffmpeg.exe",
            shutil.which("ffmpeg"),
            shutil.which("ffmpeg.exe"),
        ]
        for c in candidates:
            if c:
                try:
                    result = subprocess.run(
                        [c, "-version"],
                        capture_output=True,
                        text=True,
                        timeout=10,
                    )
                    if result.returncode == 0:
                        self._ffmpeg = c
                        return c
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    continue

        raise FileNotFoundError(
            "FFmpeg 未找到。请安装 FFmpeg 并添加到 PATH。\n"
            "Windows: 下载 https://ffmpeg.org/download.html 并解压，将 bin 目录加入 PATH。\n"
            "或使用 chocolatey: choco install ffmpeg\n"
            "或使用 winget: winget install FFmpeg"
        )

    def find_ffprobe(self) -> str:
        """查找 ffprobe."""
        if self._ffprobe:
            return self._ffprobe

        candidates = [
            "ffprobe",
            "ffprobe.exe",
            shutil.which("ffprobe"),
            shutil.which("ffprobe.exe"),
        ]
        for c in candidates:
            if c:
                try:
                    result = subprocess.run(
                        [c, "-version"],
                        capture_output=True,
                        text=True,
                        timeout=10,
                    )
                    if result.returncode == 0:
                        self._ffprobe = c
                        return c
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    continue

        raise FileNotFoundError(
            "ffprobe 未找到。请确保 FFmpeg 完整安装并添加到 PATH。"
        )

    def has_ffmpeg(self) -> bool:
        """检查 FFmpeg 是否可用."""
        try:
            self.find_ffmpeg()
            self.find_ffprobe()
            return True
        except FileNotFoundError:
            return False

    # ------------------------------------------------------------------
    # 扫描
    # ------------------------------------------------------------------

    def scan_media(self, input_dir: Path) -> list[Path]:
        """扫描目录中的媒体文件.

        Args:
            input_dir: 输入目录

        Returns:
            媒体文件路径列表
        """
        if not input_dir.exists():
            raise FileNotFoundError(f"输入目录不存在: {input_dir}")

        files: list[Path] = []
        for ext in SUPPORTED_EXTENSIONS:
            files.extend(input_dir.glob(f"*{ext}"))
            files.extend(input_dir.glob(f"*{ext.upper()}"))

        return sorted(set(files))

    # ------------------------------------------------------------------
    # 媒体信息
    # ------------------------------------------------------------------

    def probe(self, file_path: Path) -> dict[str, Any]:
        """使用 ffprobe 读取媒体信息.

        Args:
            file_path: 媒体文件路径

        Returns:
            包含 width, height, duration, fps, codec 等的字典
        """
        ffprobe = self.find_ffprobe()

        cmd = [
            ffprobe,
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            str(file_path),
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

        if result.returncode != 0:
            return {
                "error": result.stderr.strip(),
                "file": str(file_path),
            }

        try:
            data = json.loads(result.stdout)
            return self._parse_probe(data, file_path)
        except json.JSONDecodeError:
            return {"error": "无法解析 ffprobe 输出", "file": str(file_path)}

    def _parse_probe(self, data: dict[str, Any], file_path: Path) -> dict[str, Any]:
        """解析 ffprobe JSON 输出."""
        info: dict[str, Any] = {
            "file": str(file_path),
            "file_size": file_path.stat().st_size,
            "format": data.get("format", {}).get("format_name", ""),
            "duration": float(data.get("format", {}).get("duration", 0)),
        }

        for stream in data.get("streams", []):
            codec_type = stream.get("codec_type", "")
            if codec_type == "video":
                info["width"] = stream.get("width", 0)
                info["height"] = stream.get("height", 0)
                info["fps"] = self._parse_fps(stream)
                info["video_codec"] = stream.get("codec_name", "")
                info["pix_fmt"] = stream.get("pix_fmt", "")
            elif codec_type == "audio":
                info["audio_codec"] = stream.get("codec_name", "")
                info["sample_rate"] = stream.get("sample_rate", 0)

        return info

    @staticmethod
    def _parse_fps(stream: dict[str, Any]) -> float:
        """从 ffprobe stream 中解析帧率."""
        fps_str = stream.get("r_frame_rate", "0/1")
        if "/" in fps_str:
            parts = fps_str.split("/")
            if int(parts[1]) != 0:
                return float(parts[0]) / float(parts[1])
        try:
            return float(fps_str)
        except (ValueError, TypeError):
            return 0.0

    # ------------------------------------------------------------------
    # 重命名
    # ------------------------------------------------------------------

    def generate_filename(
        self,
        project_id: str,
        shot_id: str,
        provider: str,
        variant: str = "v1",
        ext: str = ".mp4",
    ) -> str:
        """生成统一命名.

        格式: {project_id}_{shot_id}_{provider}_{variant}_{timestamp}.{ext}
        """
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        safe_project = self._safe_name(project_id)
        safe_shot = self._safe_name(shot_id)
        safe_provider = self._safe_name(provider)
        safe_variant = self._safe_name(variant)
        return f"{safe_project}_{safe_shot}_{safe_provider}_{safe_variant}_{ts}{ext}"

    @staticmethod
    def _safe_name(name: str) -> str:
        """清理文件名中的不安全字符."""
        for ch in r'<>:"/\|?* ':
            name = name.replace(ch, "_")
        return name.strip("_") or "unnamed"

    # ------------------------------------------------------------------
    # 处理
    # ------------------------------------------------------------------

    def process(
        self,
        input_dir: Path,
        output_dir: Path,
        platform_key: str = "douyin",
        aspect_ratio: str = "9:16",
        strategy: str = "fit",
        video_crf: int = 23,
        video_bitrate: str = "2M",
        video_fps: int = 30,
        image_quality: int = 85,
        project_id: str = "",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """批量处理目录中的所有媒体文件.

        Args:
            input_dir: 输入目录
            output_dir: 输出目录
            platform_key: 目标平台
            aspect_ratio: 目标画幅
            strategy: 缩放策略 (fit/fill/crop)
            video_crf: 视频 CRF
            video_bitrate: 视频码率
            video_fps: 输出帧率
            image_quality: 图片质量 (0-100)
            project_id: 项目 ID（用于命名）
            dry_run: 仅分析不处理

        Returns:
            处理清单
        """
        input_dir = Path(input_dir)
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        # 获取分辨率
        try:
            platform = ConfigLoader.get_platform(platform_key)
            resolution = platform.get_resolution(aspect_ratio)
        except Exception:
            resolution = PlatformResolution(width=1080, height=1920)

        files = self.scan_media(input_dir)
        manifest: list[dict[str, Any]] = []

        for idx, file_path in enumerate(files):
            entry: dict[str, Any] = {
                "index": idx,
                "source_file": str(file_path),
                "source_size": file_path.stat().st_size,
                "source_hash": self._hash_file(file_path),
            }

            ext = file_path.suffix.lower()
            is_video = ext in VIDEO_EXTENSIONS

            # 输出文件名
            out_name = self.generate_filename(
                project_id=project_id or "media",
                shot_id=f"shot{idx:02d}",
                provider="batch",
                variant="v1",
                ext=".mp4" if is_video else ".jpg",
            )
            out_path = output_dir / out_name

            # 检查冲突
            out_path = self._resolve_conflict(out_path)

            entry["output_file"] = str(out_path)
            entry["output_name"] = out_name

            if dry_run:
                manifest.append(entry)
                continue

            try:
                if is_video:
                    self._process_video(
                        file_path, out_path, resolution, strategy,
                        video_crf, video_bitrate, video_fps,
                    )
                else:
                    self._process_image(
                        file_path, out_path, resolution, strategy, image_quality,
                    )

                entry["status"] = "success"
                entry["output_size"] = out_path.stat().st_size
                entry["output_hash"] = self._hash_file(out_path)
            except Exception as e:
                entry["status"] = "failed"
                entry["error"] = str(e)

            manifest.append(entry)

        # 保存 manifest（dry_run 模式下也保存 manifest 以便查看）
        manifest_path = output_dir / "manifest.json"
        manifest_path_str = str(manifest_path)
        csv_path = output_dir / "manifest.csv"
        csv_path_str = str(csv_path)

        if not dry_run:
            with open(manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2, default=str)

            if manifest:
                import csv
                fieldnames = ["index", "source_file", "output_file", "status",
                              "source_size", "output_size", "source_hash", "output_hash", "error"]
                with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
                    writer.writeheader()
                    for entry in manifest:
                        writer.writerow({k: entry.get(k, "") for k in fieldnames})
        else:
            manifest_path_str = ""
            csv_path_str = ""

        return {
            "total": len(files),
            "success": sum(1 for e in manifest if e.get("status") == "success"),
            "failed": sum(1 for e in manifest if e.get("status") == "failed"),
            "output_dir": str(output_dir),
            "manifest": manifest,
            "manifest_json": manifest_path_str,
            "manifest_csv": csv_path_str,
        }

    # ------------------------------------------------------------------
    # 视频处理（通过 subprocess + 参数列表）
    # ------------------------------------------------------------------

    def _process_video(
        self,
        input_path: Path,
        output_path: Path,
        resolution: PlatformResolution,
        strategy: str,
        crf: int,
        bitrate: str,
        fps: int,
    ) -> None:
        """使用 FFmpeg 处理视频."""
        ffmpeg = self.find_ffmpeg()

        cmd = [ffmpeg, "-y", "-i", str(input_path)]

        # 缩放滤镜
        scale_filter = self._build_scale_filter(resolution, strategy)
        cmd.extend(["-vf", scale_filter])

        # 帧率
        cmd.extend(["-r", str(fps)])

        # 视频编码
        cmd.extend(["-c:v", "libx264", "-crf", str(crf), "-b:v", bitrate])

        # 音频编码
        cmd.extend(["-c:a", "aac", "-b:a", "128k"])

        # 输出
        cmd.append(str(output_path))

        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if result.returncode != 0:
            raise RuntimeError(f"FFmpeg 处理失败: {result.stderr.strip()[-500:]}")

    # ------------------------------------------------------------------
    # 图片处理
    # ------------------------------------------------------------------

    def _process_image(
        self,
        input_path: Path,
        output_path: Path,
        resolution: PlatformResolution,
        strategy: str,
        quality: int,
    ) -> None:
        """使用 Pillow 处理图片."""
        from PIL import Image

        img = Image.open(input_path)

        # 根据策略调整
        if strategy == "crop":
            img = self._crop_to_aspect(img, resolution.width, resolution.height)
        elif strategy in ("fit", "fill"):
            img = self._resize_fit(img, resolution.width, resolution.height)

        # 转换 RGB（JPEG 不支持 RGBA）
        if output_path.suffix.lower() in (".jpg", ".jpeg"):
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")

        img.save(output_path, quality=quality, optimize=True)

    # ------------------------------------------------------------------
    # 缩放工具
    # ------------------------------------------------------------------

    @staticmethod
    def _build_scale_filter(resolution: PlatformResolution, strategy: str) -> str:
        """构建 FFmpeg scale 滤镜."""
        w, h = resolution.width, resolution.height
        if strategy == "fit":
            return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
        elif strategy == "fill":
            return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
        elif strategy == "crop":
            return f"scale={w}:{h}"
        return f"scale={w}:{h}"

    @staticmethod
    def _crop_to_aspect(img, target_w: int, target_h: int):
        """裁剪到目标比例."""
        from PIL import Image
        img_w, img_h = img.size
        target_ratio = target_w / target_h
        img_ratio = img_w / img_h

        if img_ratio > target_ratio:
            # 图片更宽，裁剪宽度
            new_w = int(img_h * target_ratio)
            left = (img_w - new_w) // 2
            img = img.crop((left, 0, left + new_w, img_h))
        else:
            # 图片更高，裁剪高度
            new_h = int(img_w / target_ratio)
            top = (img_h - new_h) // 2
            img = img.crop((0, top, img_w, top + new_h))

        return img.resize((target_w, target_h), Image.LANCZOS)

    @staticmethod
    def _resize_fit(img, target_w: int, target_h: int):
        """缩放以适应目标尺寸."""
        from PIL import Image
        img.thumbnail((target_w, target_h), Image.LANCZOS)

        # 创建背景
        from PIL import Image as PILImage
        bg = PILImage.new("RGB" if img.mode != "RGBA" else "RGBA",
                          (target_w, target_h), (0, 0, 0, 0))
        offset = ((target_w - img.width) // 2, (target_h - img.height) // 2)
        bg.paste(img, offset)
        return bg

    # ------------------------------------------------------------------
    # 文件工具
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_conflict(path: Path) -> Path:
        """解决文件冲突：自动增加序号."""
        if not path.exists():
            return path
        stem, ext = path.stem, path.suffix
        counter = 1
        while True:
            new_path = path.with_name(f"{stem}_{counter:03d}{ext}")
            if not new_path.exists():
                return new_path
            counter += 1

    @staticmethod
    def _hash_file(filepath: Path) -> str:
        """计算 SHA-256."""
        if not filepath.exists():
            return ""
        sha = hashlib.sha256()
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                sha.update(chunk)
        return sha.hexdigest()
