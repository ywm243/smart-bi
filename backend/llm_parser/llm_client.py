import json
import logging
import os
import re

from openai import OpenAI

logger = logging.getLogger(__name__)

_BASE_URL = "https://api.deepseek.com"
_MODEL = "deepseek-v4-flash"

_json_block_re = re.compile(r"```(?:json)?\s*\n?(.*?)\n?```", re.DOTALL)


def _extract_json(text: str) -> dict | None:
    m = _json_block_re.search(text)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(text.strip())
    except json.JSONDecodeError:
        pass
    return None


def _fields_defaults() -> dict:
    return {
        "product_type": "all",
        "date_start": "",
        "date_end": "",
        "special_states": "",
        "buy_sell": "",
        "bank_name": "",
        "cust_name": "",
        "aggregate": False,
        "top_n": None,
        "amount_filter": None,
        "dimension": "bank",
        "hedge_ratio": False,
        "appid": None,
    }


def llm_parse(text: str, system_prompt: str) -> dict | None:
    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        logger.warning("DEEPSEEK_API_KEY not set, skip LLM call")
        return None

    client = OpenAI(api_key=api_key, base_url=_BASE_URL)

    try:
        response = client.chat.completions.create(
            model=_MODEL,
            temperature=0.1,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            timeout=30,
        )
        content = response.choices[0].message.content
        if not content:
            logger.warning("LLM returned empty content")
            return None

        result = _extract_json(content)
        if result is None:
            logger.warning("Failed to parse JSON from LLM response: %.200s", content)
            return None

        defaults = _fields_defaults()
        for key, default in defaults.items():
            result.setdefault(key, default)

        logger.info("LLM parse success")
        return result

    except Exception as exc:
        logger.warning("LLM call failed: %s", exc)
        return None
