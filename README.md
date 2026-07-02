# AI 短视频生成与评估工作流

一个可运行、可扩展、可测试的 AI 短视频生成与评估工作流工具。

## 安全配置

- 所有 API Key 仅通过本地 `.env` 或系统环境变量读取，禁止写入代码。
- 从 `.env.example` 复制配置模板：`Copy-Item .env.example .env`。
- `.env`、生成结果、缓存和构建产物均已加入 `.gitignore`，不会进入公开仓库。
- 如果密钥曾写入代码、聊天记录或公开仓库，请先在对应平台撤销并重新生成。

## 产品能力与限制

### 能力

- 根据产品信息自动生成 15 秒短视频分镜（5 镜头标准结构）
- 为可灵、即梦平台生成优化的中文提示词及负面提示词
- 将"高级感、动态运镜"等抽象风格转换为结构化拍摄参数
- 完整的生成记录管理和可追溯性（SHA-256 哈希）
- 视频/图片批量处理（重命名、尺寸转换、裁剪、压缩）
- 多维度自动评估（品牌一致性、产品还原度、运动自然度、卖点清晰度、宣传风险）
- 实验对比和智能推荐
- JSON、CSV、Markdown、HTML 多格式报告

### 限制

- **可灵未接官方 API** — 使用"提示词导出 + 人工生成 + 结果导入"流程
- **即梦方向通过火山方舟官方 Seedance API 实现自动生成** — 支持提交任务、轮询状态和展示视频结果
- 自动评估仅提供创意和合规初筛，**不替代法务、平台或行业专业审核**
- FFmpeg 需要单独安装
- 多模态评估接口已预留但未实现

## 架构说明

```
用户输入 (ProductBrief YAML)
    │
    ▼
分镜生成 (StoryboardGenerator)
    │
    ├──▶ 风格参数解析 (StyleParameterParser) ── YAML 驱动
    │
    ▼
提示词生成 (KlingPromptBuilder / JimengPromptBuilder)
    │
    ▼
Provider 层 ── ManualProvider (导出/导入)
    │           KlingProvider (人工导出/导入适配器)
    │           JimengProvider (火山方舟 Seedance 官方 API)
    │           MockProvider (测试)
    ▼
媒体处理 (MediaProcessor) ── FFmpeg + Pillow
    │
    ▼
评估 (VideoEvaluator) ── rule_based / manual / mock
    │
    ▼
实验对比 (ExperimentRunner + Recommender)
    │
    ▼
报告 (ReportGenerator) ── JSON / CSV / MD / HTML
```

## 环境要求

- Python 3.11+
- FFmpeg（可选，仅媒体批处理需要）
- 可灵/即梦平台账号（可选，仅真实生成需要）

## Windows 安装步骤

### 1. 安装 Python 3.11+

从 https://www.python.org/downloads/ 下载安装，确保勾选"Add Python to PATH"。

验证：
```powershell
python --version
```

### 2. 安装 FFmpeg（可选）

**方法一：winget**
```powershell
winget install FFmpeg
```

**方法二：手动安装**
1. 从 https://ffmpeg.org/download.html 下载 Windows 版本
2. 解压到任意目录（如 `C:\ffmpeg`）
3. 将 `bin` 目录加入系统 PATH

验证：
```powershell
ffmpeg -version
ffprobe -version
```

### 3. 创建虚拟环境

```powershell
cd E:\guyu\ai_video_workflow
python -m venv venv
.\venv\Scripts\Activate.ps1
```

如果遇到执行策略限制：
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### 4. 安装项目

```powershell
pip install -e .
```

安装开发依赖（包含测试）：
```powershell
pip install -e ".[dev]"
```

## 快速开始

### Demo（无需 API Key）

```powershell
ai-video demo
```

Demo 将自动完成：加载示例 Brief → 生成分镜 → 导出提示词 → 模拟生成 → 评估 → 实验对比 → 生成报告。

输出目录：`output/demo/`

### 完整 CLI 示例

```powershell
# 1. 初始化项目
ai-video init my_project

# 2. 生成分镜
ai-video storyboard generate --brief examples/product_brief.yaml

# 3. 导出提示词到可灵
ai-video prompts export --brief examples/product_brief.yaml --provider kling

# 4. 导出提示词到即梦
ai-video prompts export --brief examples/product_brief.yaml --provider jimeng

# 5. （手动在平台生成视频后）导入结果
ai-video result import --task output/serum_demo/prompts/kling/task_abc123.json --file my_video.mp4

# 6. 批量处理媒体
ai-video media process E:\input_videos --output E:\output --platform douyin

# 7. 评估
ai-video evaluate --brief examples/product_brief.yaml --mode rule_based

# 8. 实验对比
ai-video compare --experiment examples/experiment.yaml

# 9. 生成 HTML 报告
ai-video report --project output/serum_demo --format html
```

## 项目输入输出目录示例

```
output/serum_demo/
├── storyboards/
│   └── storyboard.json          # 分镜数据
├── prompts/
│   ├── kling/
│   │   ├── task_abc123.json     # 可灵提示词任务包
│   │   └── ...
│   └── jimeng/
│       ├── task_def456.json     # 即梦提示词任务包
│       └── ...
├── results/
│   └── ...                       # 导入的生成结果
├── media/
│   ├── manifest.json             # 媒体处理清单
│   └── manifest.csv
├── experiments/
│   └── ...
├── reports/
│   ├── evaluation.html           # 评估报告
│   ├── experiment.html           # 实验对比报告
│   └── ...
└── manifest.jsonl                # 生成记录
```

## 可灵/即梦人工操作流程

1. 运行 `ai-video prompts export --brief examples/product_brief.yaml --provider kling`
2. 打开输出目录中的 JSON 任务文件
3. 复制 `positive_prompt` 到可灵平台的提示词输入框
4. 复制 `negative_prompt` 到负面提示词输入框
5. 根据 `parameters` 中的参数设置画幅、时长等
6. 生成视频并下载
7. 运行 `ai-video result import --task <任务JSON> --file <下载的视频>` 导入结果

### 如何填写工具版本和模型名称

在导出任务 JSON 中，`model_name` 字段默认值为"用户指定"。导入时建议在 `--notes` 参数中备注实际使用的模型版本：

```powershell
ai-video result import --task task.json --file video.mp4 --notes "可灵v1.5, CFG=7.5, seed=42"
```

## 配置说明

### 如何添加合法 API Provider

1. 在 `.env` 中设置 API 凭证：
```
KLING_API_KEY=your_real_key
KLING_API_BASE=https://api.kling.com/v1
```

2. 在 `configs/providers.yaml` 中启用：
```yaml
providers:
  kling:
    enabled: true
```

3. 在 `src/ai_video_workflow/providers/kling.py` 中实现 `_call_api()` 方法。

### 如何增加风格参数映射

编辑 `configs/style_mappings.yaml`：

```yaml
styles:
  你的新风格:
    shot_sizes:
      - 全景
    lighting: 自然光
    color_palette: 中性色调
    composition: 三分法
```

无需修改任何代码。

### 如何调整评估权重

编辑 `configs/default.yaml`：

```yaml
evaluation:
  weights:
    brand_consistency: 25
    product_fidelity: 30
    motion_naturalness: 15
    selling_point_clarity: 20
    promotion_safety: 10
```

系统会自动归一化。

## 风险免责声明

⚠ **重要提示：**

1. 本项目自动评估功能仅提供创意和合规初筛建议，**不替代专业法务、平台合规或行业专业审核**。
2. 提示词中的产品功效描述应基于真实产品信息，**不得扩写为未经证明的医疗或确定性效果**。
3. 最终发布内容应符合各平台（抖音、快手、小红书等）的广告规范和法律法规。
4. 使用者应自行承担使用本项目生成内容的所有责任。

## 运行测试

```powershell
cd E:\guyu\ai_video_workflow
pip install -e ".[dev]"
pytest tests/ -v
```

测试不需要：
- 真实视频平台账号
- FFmpeg
- 任何 API Key

## 常见错误排查

### `ModuleNotFoundError: No module named 'ai_video_workflow'`

未安装项目：
```powershell
pip install -e .
```

### `FFmpeg 未找到`

FFmpeg 未安装或未加入 PATH。参见上方安装步骤。如果不需要媒体处理功能，可以忽略此错误。

### `pydantic 版本错误`

需要 Pydantic v2：
```powershell
pip install "pydantic>=2.0"
```

### `UnicodeEncodeError`

确保使用 UTF-8 编码：
```powershell
$env:PYTHONUTF8 = "1"
```

或在 PowerShell profile 中添加：
```powershell
[System.Environment]::SetEnvironmentVariable('PYTHONUTF8', '1', 'User')
```

### 虚拟环境无法激活

```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
.\venv\Scripts\Activate.ps1
```

## 后续接入可灵/即梦合法 API 的位置

| 文件 | 说明 |
|------|------|
| `src/ai_video_workflow/providers/kling.py` | 实现 `_call_api()` 和 `poll_task()` |
| `src/ai_video_workflow/providers/jimeng.py` | 实现 `_call_api()` 和 `poll_task()` |
| `src/ai_video_workflow/providers/base.py` | Provider 抽象接口 |
| `configs/providers.yaml` | 启用 Provider 并配置参数 |
| `.env` | 添加 API Key 和 Base URL |

## 已知限制

1. 分镜仅支持 5 镜头 15 秒结构（可通过修改 `configs/default.yaml` 调整时间分布）
2. 多模态评估接口（multimodal_adapter）已预留但未实现
3. 不含可灵官方 API 调用；即梦方向使用火山方舟 Seedance 官方 API
4. 视频质量评估依赖媒体元数据，不做内容层面的 AI 分析
5. 中文 Windows 路径可能存在编码问题，建议使用纯英文路径或设置 `PYTHONUTF8=1`

## License

MIT
