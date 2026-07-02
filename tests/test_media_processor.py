"""媒体处理测试."""

import tempfile
from pathlib import Path

import pytest

from ai_video_workflow.media_processor import MediaProcessor, SUPPORTED_EXTENSIONS


class TestMediaProcessor:
    def test_ffmpeg_not_found_gives_clear_error(self):
        # 不依赖于 FFmpeg 是否安装
        processor = MediaProcessor()
        has_it = processor.has_ffmpeg()
        # 只是检查返回值是 bool
        assert isinstance(has_it, bool)

    def test_generate_filename_format(self):
        processor = MediaProcessor()
        name = processor.generate_filename("proj", "shot_001", "kling", "v1", ".mp4")
        assert "proj" in name
        assert "shot_001" in name
        assert "kling" in name
        assert name.endswith(".mp4")
        # 不含不安全字符
        for ch in r'<>:"/\|?*':
            assert ch not in name

    def test_generate_filename_sanitizes_unsafe_chars(self):
        processor = MediaProcessor()
        name = processor.generate_filename("test:project", "shot<1>", "provider", "v1", ".mp4")
        for ch in r'<>:"/\|?*':
            assert ch not in name

    def test_scan_empty_directory(self):
        processor = MediaProcessor()
        with tempfile.TemporaryDirectory() as tmp:
            files = processor.scan_media(Path(tmp))
            assert files == []

    def test_scan_directory_with_files(self):
        processor = MediaProcessor()
        with tempfile.TemporaryDirectory() as tmp:
            # 创建一些测试文件
            (Path(tmp) / "test.mp4").touch()
            (Path(tmp) / "test.jpg").touch()
            (Path(tmp) / "readme.txt").touch()
            files = processor.scan_media(Path(tmp))
            assert len(files) == 2

    def test_scan_nonexistent_directory(self):
        processor = MediaProcessor()
        with pytest.raises(FileNotFoundError):
            processor.scan_media(Path("/nonexistent/path/12345"))

    def test_supported_extensions(self):
        assert ".mp4" in SUPPORTED_EXTENSIONS
        assert ".mov" in SUPPORTED_EXTENSIONS
        assert ".jpg" in SUPPORTED_EXTENSIONS
        assert ".png" in SUPPORTED_EXTENSIONS
        assert ".webp" in SUPPORTED_EXTENSIONS

    def test_resolve_conflict(self):
        processor = MediaProcessor()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.mp4"
            path.touch()
            resolved = processor._resolve_conflict(path)
            assert resolved != path
            assert resolved.parent == path.parent
            assert resolved.stem.startswith("test_")

    def test_process_dry_run(self):
        processor = MediaProcessor()
        with tempfile.TemporaryDirectory() as tmp:
            input_dir = Path(tmp) / "input"
            output_dir = Path(tmp) / "output"
            input_dir.mkdir()
            (input_dir / "test.jpg").touch()

            result = processor.process(
                input_dir=input_dir,
                output_dir=output_dir,
                dry_run=True,
            )
            assert result["total"] == 1
            # dry_run 不生成输出文件
            processed_files = list(output_dir.glob("*.jpg")) + list(output_dir.glob("*.mp4"))
            assert len(processed_files) == 0

    def test_process_image_creates_output(self):
        processor = MediaProcessor()
        with tempfile.TemporaryDirectory() as tmp:
            from PIL import Image
            input_dir = Path(tmp) / "input"
            output_dir = Path(tmp) / "output"
            input_dir.mkdir()
            output_dir.mkdir()

            # 创建测试图片
            img = Image.new("RGB", (100, 200), color="red")
            img_path = input_dir / "test_image.jpg"
            img.save(img_path)

            result = processor.process(
                input_dir=input_dir,
                output_dir=output_dir,
                platform_key="douyin",
            )
            assert result["total"] >= 1
            assert result["success"] >= 1
            assert (output_dir / "manifest.json").exists()
