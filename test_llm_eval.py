"""LLM 评估测试脚本 — debug."""
import json
import yaml
from ai_video_workflow.models import ProductBrief
from ai_video_workflow.storyboard import StoryboardGenerator
from ai_video_workflow.evaluator import VideoEvaluator, _get_llm

with open("examples/product_brief.yaml", "r", encoding="utf-8") as f:
    data = yaml.safe_load(f)
brief = ProductBrief(**data)

gen = StoryboardGenerator()
sb = gen.generate(brief)

evaluator = VideoEvaluator()
shots_summary = evaluator._build_shots_summary(sb)
prompt = evaluator._build_evaluation_prompt(brief, shots_summary)

print(f"Prompt length: {len(prompt)} chars")
print("Calling LLM...")
llm = _get_llm()
result = llm.chat_json(prompt=prompt, system_prompt=evaluator._EVAL_SYSTEM_PROMPT, temperature=0.3, timeout=300)

print(f"Success: {result['success']}")
if result['data']:
    print(f"Data keys: {list(result['data'].keys())}")
    print(f"Data:\n{json.dumps(result['data'], ensure_ascii=False, indent=2)[:2000]}")
else:
    print(f"Error: {result.get('error', 'unknown')}")
