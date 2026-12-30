"""생성 LLM 호출 (OpenAI 호환 chat completions). 키가 없거나 꺼져 있으면 None 을 돌려주고, 부르는 쪽이 LLM 없는 경로로 간다."""
import json

import httpx

from . import config


class LLMError(Exception):
    pass


USAGE = {"calls": 0, "in": 0, "out": 0}         # 이 프로세스에서 쓴 토큰 (평가 끝에 비용을 찍는다 — 사용자 11-02)


def cost_line():
    usd = USAGE["in"] / 1e6 * config.PRICE_IN + USAGE["out"] / 1e6 * config.PRICE_OUT
    return f"API 비용: 호출 {USAGE['calls']}번 · 입력 {USAGE['in']:,} · 출력 {USAGE['out']:,} 토큰 → ${usd:.3f} (약 {usd * 1400:,.0f}원)"


def chat(model, system, user, json_mode=False, timeout=120, effort=None):
    if not config.LLM_ON:
        return None
    body = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if effort:
        body["reasoning_effort"] = effort
    for attempt in range(2):                        # 응답 시간 초과는 한 번 더 (10-30 평가 q19: read timeout)
        try:
            r = httpx.post(f"{config.OPENAI_URL}/chat/completions", json=body, timeout=timeout,
                           headers={"Authorization": f"Bearer {config.OPENAI_KEY}"})
            break
        except httpx.TimeoutException as e:
            if attempt:
                raise LLMError(f"시간 초과: {e}") from e
    if r.status_code != 200:
        raise LLMError(f"{r.status_code} {r.text[:200]}")
    data = r.json()
    u = data.get("usage") or {}
    USAGE["calls"] += 1
    USAGE["in"] += u.get("prompt_tokens", 0)
    USAGE["out"] += u.get("completion_tokens", 0)                 # 추론 토큰 포함
    return data["choices"][0]["message"]["content"]


def chat_json(model, system, user, effort=None):
    out = chat(model, system, user, json_mode=True, effort=effort)
    if out is None:
        return None
    try:
        return json.loads(out)
    except json.JSONDecodeError as e:
        raise LLMError(f"JSON 아님: {out[:200]}") from e
