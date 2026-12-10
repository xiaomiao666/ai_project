import json

from openai import OpenAI

from app.chat.prompts import SYSTEM_PROMPT, USER_PROMPT_TEMPLATE
from app.core.config import Settings

REFUSAL = "当前选定知识库的已入库资料中没有足够证据，无法确定。"


def answer_from_evidence(
    question: str,
    evidence: list[dict],
    settings: Settings,
    history: list[dict] | None = None,
) -> dict:
    api_key = settings.chat_api_key or settings.embedding_api_key
    if not api_key:
        raise RuntimeError("未配置阿里云百炼 Chat API Key")

    base_url = (
        settings.chat_api_base_url
        or settings.embedding_api_base_url
        or "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    model = settings.chat_model or "qwen3.8-max"
    evidence_text = "\n\n".join(
        f"[{item['source_id']}] 文档：{item['title']}（{item['filename']}；{item['location']}）\n"
        f"片段：\n{item['text']}"
        for item in evidence
    )
    history_text = (
        "\n".join(
            f"{'用户' if item['role'] == 'user' else '助手'}：{item['content']}"
            for item in (history or [])
        )
        or "（这是新对话）"
    )
    with OpenAI(api_key=api_key, base_url=base_url, timeout=90, max_retries=0) as client:
        response = client.chat.completions.create(
            model=model,
            temperature=0,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": USER_PROMPT_TEMPLATE.format(
                        history_text=history_text,
                        question=question,
                        evidence_text=evidence_text,
                    ),
                },
            ],
        )
    content = response.choices[0].message.content or ""
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        return {"answer": REFUSAL, "source_ids": []}
    answer = parsed.get("answer")
    source_ids = parsed.get("source_ids")
    if not isinstance(answer, str) or not answer.strip() or not isinstance(source_ids, list):
        return {"answer": REFUSAL, "source_ids": []}

    allowed_ids = {item["source_id"] for item in evidence}
    cited_ids = list(
        dict.fromkeys(item for item in source_ids if isinstance(item, str) and item in allowed_ids)
    )
    if not cited_ids:
        return {"answer": REFUSAL, "source_ids": []}
    return {"answer": answer.strip(), "source_ids": cited_ids}
