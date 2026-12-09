"""② 해석 보조에 쓸 LLM 호출 어댑터 (OpenAI Chat Completions API).

llm_assist.make_fallback()이 요구하는 complete(system, user, schema) -> str 을 구현한다. 키와 모델은 환경 변수로만 받는다.
  OPENAI_API_KEY      없으면 AI 보조가 꺼진다 (기본값). 코드와 저장소에는 키를 두지 않는다.
  FINDWISE_LLM_MODEL  모델 이름 (기본 gpt-4o-mini). 추론(reasoning) 모델은 답을 비울 수 있어 일반 소형 모델을 권한다.
  FINDWISE_LLM        off / 0 / false 이면 키가 있어도 끈다 (시연 중 즉시 끄는 스위치)
오류 문구에는 키와 요청 내용을 넣지 않는다. 어떤 오류든 make_fallback이 '추천 없음'으로 처리한다.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Mapping, Optional
from urllib.parse import urlparse

DEFAULT_MODEL = "gpt-4o-mini"
API_URL = "https://api.openai.com/v1/chat/completions"
TIMEOUT_S = 8.0  # 보고 한 건에서 최대 5번 부르므로 한 번은 짧게 끊는다
MAX_COMPLETION_TOKENS = 60  # 답은 {"type": "..."} 한 줄이다
MAX_RESPONSE_BYTES = 64 * 1024
OFF_VALUES = {"off", "0", "false", "no"}
_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


class LlmServiceError(RuntimeError):
    """LLM 서비스 호출 실패. 키나 요청 내용을 담지 않는다."""


def _strip_fence(text: str) -> str:
    text = text.strip()
    match = _FENCE.match(text)
    return match.group(1) if match else text


class OpenAIClient:
    def __init__(self, api_key: str, *, model: str = DEFAULT_MODEL, url: str = API_URL, timeout: float = TIMEOUT_S):
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("API 키가 필요합니다.")
        parsed = urlparse(url)
        # 키가 평문으로 나가지 않게 https만 허용한다. (시험용 로컬 서버만 예외)
        if not (parsed.scheme == "https" or (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"))):
            raise ValueError("LLM 주소는 https여야 합니다.")
        self._key = api_key.strip()
        self.model, self.url, self.timeout = model, url, timeout

    def __repr__(self) -> str:  # 키가 로그에 찍히지 않게 한다
        return f"OpenAIClient(model={self.model!r})"

    def complete(self, system: str, user: str, schema: dict) -> str:
        """schema는 쓰지 않는다. JSON 형식만 강제하고(response_format), 값은 llm_assist.parse_type이 엄격히 검사한다."""
        body = json.dumps({
            "model": self.model,
            "max_completion_tokens": MAX_COMPLETION_TOKENS,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.url, data=body, method="POST", headers={
            "content-type": "application/json", "authorization": f"Bearer {self._key}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES)
        except urllib.error.HTTPError as error:
            raise LlmServiceError(f"LLM 서비스가 오류({error.code})를 돌려줬습니다.") from None
        except (urllib.error.URLError, OSError):  # 시간 초과 포함
            raise LlmServiceError("LLM 서비스에 연결하지 못했습니다.") from None
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise LlmServiceError("LLM 서비스 응답을 읽을 수 없습니다.") from None
        choices = data.get("choices") if isinstance(data, dict) else None
        first = choices[0] if isinstance(choices, list) and choices else None
        message = first.get("message") if isinstance(first, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LlmServiceError("LLM 서비스 응답에 글이 없습니다.")
        return _strip_fence(content)


def from_env(environ: Optional[Mapping[str, str]] = None) -> Optional[OpenAIClient]:
    """환경 변수에서 클라이언트를 만든다. 키가 없거나 꺼져 있으면 None (AI 보조 없음)."""
    env = os.environ if environ is None else environ
    key = (env.get("OPENAI_API_KEY") or "").strip()
    if not key or (env.get("FINDWISE_LLM") or "").strip().lower() in OFF_VALUES:
        return None
    return OpenAIClient(key, model=(env.get("FINDWISE_LLM_MODEL") or "").strip() or DEFAULT_MODEL)
