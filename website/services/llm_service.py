from openai import OpenAI

import config


def is_available():
    return bool(config.LLM_API_KEY and config.LLM_MODEL)


def get_model():
    return config.LLM_MODEL


def get_base_url():
    return config.LLM_BASE_URL


def call_llm(prompt):
    if not is_available():
        raise ValueError("LLM_API_KEY 或 LLM_MODEL 未配置")

    client = OpenAI(
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
    )

    response = client.chat.completions.create(
        model=config.LLM_MODEL,
        messages=[
            {"role": "system", "content": "你是一个 GEE 转 OGE 的代码转换助手，只返回 JSON。", },
            {"role": "user", "content": prompt, },
        ],
        temperature=0.2,
    )

    return response.choices[0].message.content
