"""测试 Seedream 图片生成."""
import json, urllib.request, urllib.error, base64, os
from datetime import datetime

from ai_video_workflow.config import get_env


API_KEY = get_env("SEEDREAM_API_KEY") or get_env("LLM_API_KEY")
API_BASE = get_env("SEEDREAM_API_BASE") or get_env(
    "LLM_API_BASE", "https://ark.cn-beijing.volces.com/api/v3"
)
MODEL = get_env("SEEDREAM_MODEL")

if not API_KEY or not MODEL:
    raise SystemExit("请在 .env 中配置 SEEDREAM_API_KEY 和 SEEDREAM_MODEL")

print("=== 测试 Seedream 图片生成 ===")
payload = json.dumps({
    "model": MODEL,
    "prompt": "透明磨砂玻璃瓶精华液，银色滴管，淡金色液体，柔和侧逆光，浅景深，产品摄影，高级感，极简风格，竖屏9:16",
    "size": "1080x1920",
    "response_format": "b64_json",
    "watermark": False,
}).encode("utf-8")

req = urllib.request.Request(
    f"{API_BASE}/images/generations",
    data=payload,
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {API_KEY}"},
    method="POST",
)

try:
    with urllib.request.urlopen(req, timeout=90) as resp:
        print(f"Status: {resp.status}")
        data = json.loads(resp.read().decode("utf-8"))
        if "data" in data and data["data"]:
            img = data["data"][0]
            if "b64_json" in img and img["b64_json"]:
                # 保存图片
                os.makedirs("output/seedream_test", exist_ok=True)
                fname = f"output/seedream_test/test_{datetime.now().strftime('%H%M%S')}.png"
                with open(fname, "wb") as f:
                    f.write(base64.b64decode(img["b64_json"]))
                print(f"✅ 图片已保存: {fname}")
                print(f"   Size: {img.get('size', 'unknown')}")
            elif "url" in img:
                print(f"✅ URL: {img['url']}")
            else:
                print(f"Got data keys: {list(img.keys())}")
        usage = data.get("usage", {})
        print(f"   Tokens: {usage}")
except urllib.error.HTTPError as e:
    body = e.read().decode("utf-8", errors="replace")
    print(f"HTTP {e.code}: {body[:800]}")
except Exception as e:
    print(f"Error: {e}")
