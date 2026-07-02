"""测试 Web 应用所有端点."""
import urllib.request, urllib.parse, json, sys, time

BASE = "http://127.0.0.1:8000"

def test(name, path, data=None):
    print(f"--- {name} ---")
    try:
        body = urllib.parse.urlencode(data or {}).encode() if data else None
        req = urllib.request.Request(f"{BASE}{path}", data=body)
        with urllib.request.urlopen(req, timeout=120) as resp:
            r = json.loads(resp.read())
            print(json.dumps(r, ensure_ascii=False, indent=2)[:500])
            return r
    except Exception as e:
        print(f"ERROR: {e}")
        return None

# 1. 产品搜索
test("产品搜索", "/api/product/search", {"query": "珀莱雅双抗精华"})

# 2. 分镜生成
test("分镜生成", "/api/storyboard/generate", {"product_name": "测试精华"})

# 3. 评估
test("评估", "/api/evaluate", {"product_name": "测试精华"})

# 4. 风险检查
test("风险检查", "/api/risk/check", {"text": "根治永久有效"})

# 5. 图片生成 (Seedream)
r = test("图片生成", "/api/image/generate", {"prompt": "透明玻璃瓶精华液，高级感产品摄影", "shot_index": "0"})
if r and r.get("success"):
    b64 = r.get("b64", "")
    if b64:
        print(f"  ✅ 图片 base64 长度: {len(b64)}")
        import base64, os
        os.makedirs("output/web_images", exist_ok=True)
        with open("output/web_images/test_preview.png", "wb") as f:
            f.write(base64.b64decode(b64))
        print(f"  已保存: output/web_images/test_preview.png")
