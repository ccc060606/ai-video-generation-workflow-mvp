import io
import json
from unittest.mock import patch

from ai_video_workflow.models import ExportTask, GenerationRecord, GenerationStatus
from ai_video_workflow.providers.jimeng import JimengProvider


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.data).encode("utf-8")


def make_provider():
    return JimengProvider({
        "api_key": "test-key",
        "api_base": "https://ark.example/api/v3",
        "model_name": "seedance-test",
    })


def make_task():
    return ExportTask(
        project_id="demo",
        shot_id="shot-1",
        provider="jimeng",
        model_name="seedance-test",
        positive_prompt="产品瓶身，镜头推进",
        negative_prompt="变形",
        aspect_ratio="9:16",
        duration_seconds=5,
    )


def test_submit_task_returns_remote_id():
    with patch("urllib.request.urlopen", return_value=FakeResponse({"id": "cgt-123"})):
        record = make_provider().submit_task(make_task())
    assert record.run_id == "cgt-123"
    assert record.generation_status == GenerationStatus.SUBMITTED


def test_submit_task_builds_official_endpoint_and_payload():
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"id": "cgt-456"})

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        make_provider().submit_task(make_task())
    assert captured["url"].endswith("/contents/generations/tasks")
    assert captured["payload"]["model"] == "seedance-test"
    assert "--ratio 9:16 --dur 5" in captured["payload"]["content"][0]["text"]


def test_poll_completed_task_returns_video_url():
    data = {"status": "succeeded", "content": {"video_url": "https://cdn.example/video.mp4"}}
    record = GenerationRecord(project_id="demo", run_id="cgt-1", provider="jimeng")
    with patch("urllib.request.urlopen", return_value=FakeResponse(data)):
        result = make_provider().poll_task(record)
    assert result.generation_status == GenerationStatus.COMPLETED
    assert result.output_file == "https://cdn.example/video.mp4"


def test_poll_failed_task_preserves_error():
    data = {"status": "failed", "error": {"code": "BadInput", "message": "invalid prompt"}}
    record = GenerationRecord(project_id="demo", run_id="cgt-2", provider="jimeng")
    with patch("urllib.request.urlopen", return_value=FakeResponse(data)):
        result = make_provider().poll_task(record)
    assert result.generation_status == GenerationStatus.FAILED
    assert result.error_message == "invalid prompt"


def test_unconfigured_provider_fails_without_network():
    provider = JimengProvider({"api_key": "", "api_base": "", "model_name": ""})
    provider._api_key = ""
    provider._api_base = ""
    provider._model = ""
    result = provider.submit_task(make_task().model_copy(update={"model_name": ""}))
    assert result.generation_status == GenerationStatus.FAILED
    assert "未配置" in result.error_message
