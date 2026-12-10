"""Vercel 함수 /api/transcribe: 녹음 한 건을 글자로 바꾼다 (Soniox 비동기 변환).

요청: POST /api/transcribe, 본문 = 녹음 파일 원본(바이너리), Content-Type = audio/webm, audio/mp4 등.
      (base64나 JSON으로 감싸지 않는다. 감싸면 크기가 3분의 1쯤 늘어 Vercel 본문 한도에 먼저 걸린다.)
응답: 200 {"text", "audio_sha256", "audio_bytes", "model", "warnings"}
      400 형식 오류 / 403 다른 사이트에서 온 요청 / 405 POST가 아님 / 413 너무 큼 / 415 지원하지 않는 형식
      422 녹음 내용 문제 / 502 변환 서비스 오류 / 503 키 없음·backend 코드 없음
Soniox API 키는 환경 변수 SONIOX_API_KEY에서만 읽는다(Vercel 프로젝트 설정에 넣는다). 저장소·응답·로그에 남기지 않는다.
녹음은 변환이 끝나면 Soniox에서 지우고, 이 서버에는 저장하지 않는다.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

DRAIN_MAX = 8 * 1024 * 1024  # 413으로 거절할 때 버릴 본문의 최대 크기 (한도 4MB보다 커야 한도 바로 위 요청이 끊기지 않는다)


def _find_backend():
    here = Path(__file__).resolve()
    for base in (here.parents[2], here.parents[1], Path.cwd()):
        if (base / "backend" / "app" / "radio_transcribe.py").is_file():
            return base / "backend"
    return None


_BACKEND = _find_backend()
_IMPORT_ERROR = ""
transcribe = None
if _BACKEND is None:
    _IMPORT_ERROR = "backend/app 코드를 찾지 못했습니다. Vercel 프로젝트의 Root Directory와 포함 파일 설정을 확인해 주세요."
else:
    if str(_BACKEND) not in sys.path:
        sys.path.insert(0, str(_BACKEND))
    try:
        from app.radio.soniox_probe import ProbeError  # noqa: E402
        from app.radio_transcribe import (MAX_AUDIO_BYTES, TranscribeInputError, audio_suffix,  # noqa: E402
                                          transcribe)
    except ImportError as error:
        _IMPORT_ERROR = f"변환 모듈을 불러오지 못했습니다: {error}"
        transcribe = None
MAX_BODY = MAX_AUDIO_BYTES if transcribe else 4 * 1024 * 1024


class handler(BaseHTTPRequestHandler):
    def _send(self, status, payload):
        body = json.dumps(payload, allow_nan=False, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _reject(self, status, message):
        self._send(status, {"error": message})

    def do_POST(self):
        if transcribe is None:
            return self._reject(503, _IMPORT_ERROR)
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            return self._reject(403, "같은 사이트에서 요청해 주세요.")
        if not os.environ.get("SONIOX_API_KEY"):
            return self._reject(503, "변환 서비스 키가 설정되지 않았습니다. Vercel 환경 변수 SONIOX_API_KEY를 확인해 주세요.")
        content_type = self.headers.get("Content-Type") or ""
        try:
            audio_suffix(content_type)
        except TranscribeInputError as error:
            return self._reject(415, str(error))
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._reject(400, "녹음 파일 크기를 알 수 없습니다.")
        if length < 1:
            return self._reject(400, "녹음이 비어 있습니다.")
        if length > MAX_BODY:
            # 읽지 않은 본문이 남은 채 응답하면 Windows 등에서 클라이언트가 413을 받기 전에 연결이 끊긴다.
            left = min(length, DRAIN_MAX)
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
            return self._reject(413, "녹음이 너무 큽니다. 더 짧게 녹음해 주세요.")
        audio = self.rfile.read(length)
        if len(audio) != length:
            return self._reject(400, "녹음 파일을 끝까지 받지 못했습니다.")
        try:
            result = transcribe(audio, content_type)
        except TranscribeInputError as error:
            return self._reject(422, str(error))
        except ProbeError:
            # Soniox의 응답 내용은 화면에 돌려주지 않는다 (키·계정 정보가 섞일 수 있다)
            return self._reject(502, "변환 서비스에 문제가 있습니다. 잠시 뒤 다시 시도해 주세요.")
        self._send(200, result)

    def _not_allowed(self):
        self.send_response(405)
        self.send_header("Allow", "POST")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        body = json.dumps({"error": "POST 요청이 필요합니다."}, ensure_ascii=False).encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_PUT = do_DELETE = do_PATCH = _not_allowed

    def log_message(self, format, *args):  # 녹음·키가 로그에 남지 않도록 기본 로그를 끈다
        pass
