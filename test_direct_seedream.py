"""直接测试 Seedream API."""
import base64
import json
import os
import urllib.error
import urllib.request

from ai_video_workflow.config import get_env


API_KEY = get_env("SEEDREAM_API_KEY") or get_env("LLM_API_KEY")
API_BASE = get_env(
    "SEEDREAM_API_BASE", "https://ark.cn-beijing.volces.com/api/v3"
)
MODEL = get_env("SEEDREAM_MODEL")

if not API_KEY or not MODEL:
    raise SystemExit("请在 .env 中配置 SEEDREAM_API_KEY 和 SEEDREAM_MODEL")

# 不传 size，用默认
print("=== 不传 size ===")
payload = json.dumps({
    "model": MODEL,
    "prompt": "透明磨砂玻璃瓶精华液，银色滴管，产品摄影，高级感",
    "response_format": "b64_json",
    "watermark": False,
}).encode("utf-8")
req = urllib.request.Request(f"{API_BASE}/images/generations", data=payload,
    headers={"Content-Type":"application/json","Authorization":f"Bearer {API_KEY}"}, method="POST")
try:
    resp = urllib.request.urlopen(req, timeout=120)
    data = json.loads(resp.read())
    print(f"OK: {data.get('data',[{}])[0].get('size','?')}")
    b64 = data["data"][0].get("b64_json","")
    if b64:
        os.makedirs("output/web_images", exist_ok=True)
        with open("output/web_images/direct_test.png", "wb") as f:
            f.write(base64.b64decode(b64))
        print(f"✅ Saved! len={len(b64)}")
    else:
        print(f"No b64, keys: {list(data['data'][0].keys())}")
except urllib.error.HTTPError as e:
    print(f"HTTP {e.code}: {e.read().decode()[:500]}")
