"""① 녹음 → 글자: 브라우저에서 올라온 녹음 한 건을 Soniox 비동기 API로 변환한다.

Vercel 함수(frontend/api/transcribe.py)가 부르는 계산부다. HTTP·환경 변수 처리는 함수 쪽, 변환 흐름은 여기서 한다.
  - Soniox 호출은 app.radio.soniox_probe의 SonioxClient를 그대로 쓴다 (전송 계층을 바꿔 끼울 수 있어 키 없이 시험된다).
  - 녹음은 변환이 끝나면(실패해도) Soniox에서 지운다. 서버에는 아무것도 저장하지 않는다.
  - 받은 녹음의 SHA-256을 응답에 기록한다. 화면이 보낸 녹음과 같은 파일이 변환됐는지 대조할 수 있다.
  - 구역명 사전(환경 변수 FINDWISE_GAZETTEER가 가리키는 파일)이 있으면 이름·별칭을 Soniox 용어(context.terms)로 보낸다.
    없으면 무전 기본 용어만 보낸다.
오류: 녹음이 잘못된 경우 TranscribeInputError(ValueError), Soniox 쪽 문제는 ProbeError.
"""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import Optional

from .radio.soniox_probe import (DEFAULT_MODEL, RADIO_TERMS, ProbeError, SonioxClient, api_context,
                                 build_context, transcript_text)

MAX_AUDIO_BYTES = 4 * 1024 * 1024  # Vercel 함수가 받는 요청 본문 한도(4.5MB)보다 조금 작게 둔다
WAIT_TIMEOUT_S = 55.0
# 브라우저 MediaRecorder가 내는 형식 위주 (Soniox가 받는 형식: aac aiff amr asf flac mp3 ogg wav webm m4a mp4)
SUFFIX_BY_TYPE = {
    "audio/webm": ".webm", "video/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
    "audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
    "audio/aac": ".aac", "audio/flac": ".flac", "audio/amr": ".amr", "audio/aiff": ".aiff", "audio/x-aiff": ".aiff",
}
MIME_BY_SUFFIX = {".webm": "audio/webm", ".ogg": "audio/ogg", ".m4a": "audio/mp4", ".mp3": "audio/mpeg",
                  ".wav": "audio/wav", ".aac": "audio/aac", ".flac": "audio/flac", ".amr": "audio/amr",
                  ".aiff": "audio/aiff"}


class TranscribeInputError(ValueError):
    """녹음 자체가 잘못된 경우 (비어 있음, 너무 큼, 지원하지 않는 형식)."""


class AudioClient(SonioxClient):
    def upload_bytes(self, name: str, mime: str, data: bytes) -> dict:
        return self._request("POST", "/files", multipart={"file": (name, mime, data)})


def audio_suffix(content_type: str) -> str:
    """Content-Type(예: 'audio/webm;codecs=opus')에서 파일 확장자를 정한다."""
    kind = (content_type or "").split(";")[0].strip().lower()
    suffix = SUFFIX_BY_TYPE.get(kind)
    if suffix is None:
        raise TranscribeInputError(f"지원하지 않는 녹음 형식입니다: {kind or '(없음)'}")
    return suffix


def default_context() -> dict:
    """구역명 사전이 있으면 이름·별칭을, 없으면 무전 기본 용어만 담은 Soniox context."""
    path = os.environ.get("FINDWISE_GAZETTEER", "").strip()
    if path and Path(path).is_file():
        return api_context(build_context(path)) or {}
    return {"general": [{"key": "domain", "value": "산악 실종자 수색 구조 무전"},
                        {"key": "language", "value": "Korean"}],
            "terms": list(RADIO_TERMS)}


def transcribe(audio: bytes, content_type: str, *, client: Optional[SonioxClient] = None, model: str = DEFAULT_MODEL,
               context: Optional[dict] = None, sleep=time.sleep) -> dict:
    """녹음 1건을 글자로 바꿔 {"text", "audio_sha256", "audio_bytes", "model", "warnings"}를 돌려준다.

    client를 주지 않으면 환경 변수 SONIOX_API_KEY로 만든다. 키는 어디에도 기록하거나 돌려주지 않는다.
    """
    if not audio:
        raise TranscribeInputError("녹음이 비어 있습니다")
    if len(audio) > MAX_AUDIO_BYTES:
        raise TranscribeInputError(f"녹음이 너무 큽니다 (최대 {MAX_AUDIO_BYTES // (1024 * 1024)}MB)")
    suffix = audio_suffix(content_type)
    digest = hashlib.sha256(audio).hexdigest()
    if client is None:
        client = AudioClient(os.environ.get("SONIOX_API_KEY", ""))
    elif not hasattr(client, "upload_bytes"):
        raise TypeError("client에는 upload_bytes가 있어야 합니다")
    if context is None:
        context = default_context()

    uploaded = client.upload_bytes(f"radio{suffix}", MIME_BY_SUFFIX[suffix], audio)
    created = None
    try:
        created = client.create(uploaded["id"], model, ["ko"], context or None)
        client.wait(created["id"], timeout_s=WAIT_TIMEOUT_S, sleep=sleep)
        text = transcript_text(client.transcript(created["id"]))
    finally:
        for delete, target in ((client.delete_transcription, created and created["id"]),
                               (client.delete_file, uploaded["id"])):
            if target:
                try:
                    delete(target)
                except ProbeError:
                    pass  # 정리 실패가 변환 결과나 원래 오류를 가리지 않게 한다
    warnings = [] if text else ["변환 결과가 비어 있습니다. 다시 녹음해 주세요."]
    return {"text": text, "audio_sha256": digest, "audio_bytes": len(audio), "model": model, "warnings": warnings}
