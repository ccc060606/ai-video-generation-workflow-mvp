"""快速测试 Seedream 图片生成 — 2K."""
import urllib.request, urllib.parse, json, base64, os
print('=== Seedream 2K ===')
data = urllib.parse.urlencode({
    'prompt': '透明磨砂玻璃瓶精华液，银色滴管，柔和侧逆光，产品摄影，高级感',
    'shot_index': '0'
}).encode()
req = urllib.request.Request('http://127.0.0.1:8080/api/image/generate', data=data)
try:
    resp = urllib.request.urlopen(req, timeout=120)
    r = json.loads(resp.read())
    print(f'success={r["success"]}')
    if r['success'] and r.get('b64'):
        os.makedirs('output/web_images', exist_ok=True)
        with open('output/web_images/preview_2k.png', 'wb') as f:
            f.write(base64.b64decode(r['b64']))
        print(f'✅ 图片已保存! len={len(r["b64"])}')
    else:
        print(f'error={r.get("error","")}')
except Exception as e:
    print(f'ERROR: {e}')
