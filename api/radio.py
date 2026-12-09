"""Vercel 함수 /api/radio: 무전 해석(extract)과 지휘관 처리(review).

개발 서버(vite.config.ts)가 Python을 부르던 것과 같은 일을 배포 환경에서 한다. 계산은 backend/app/radio_preview.py가
하고, 이 파일은 HTTP 요청을 받아 넘겨 주는 얇은 껍데기다.

요청: POST /api/radio, JSON 본문 = radio_preview 요청 + "grid" (프런트엔드 gridManifest(analysisGrid) 결과).
응답: 성공 200, 입력 오류 422 {"error": "..."}, 그 밖의 형식 오류 400, 허용하지 않는 요청 403·405, 너무 큼 413.
서버에는 아무것도 저장하지 않는다. 필요한 상태(셀 값, 반영된 보고 id)는 요청마다 화면이 보낸다.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

MAX_BODY = 64 * 1024  # 개발 서버의 report 입력 제한과 같다
DRAIN_MAX = 1024 * 1024  # 413으로 거절할 때 버릴 본문의 최대 크기


def _find_backend():
    here = Path(__file__).resolve()
    for base in (here.parents[2], here.parents[1], Path.cwd()):
        if (base / "backend" / "app" / "radio_preview.py").is_file():
            return base / "backend"
    return None


_BACKEND = _find_backend()
_IMPORT_ERROR = ""
run = None
if _BACKEND is None:
    _IMPORT_ERROR = "backend/app 코드를 찾지 못했습니다. Vercel 프로젝트의 Root Directory와 포함 파일 설정을 확인해 주세요."
else:
    if str(_BACKEND) not in sys.path:
        sys.path.insert(0, str(_BACKEND))
    try:
        from app.radio_preview import run  # noqa: E402
    except ImportError as error:  # numpy 등 의존성이 빠졌을 때
        _IMPORT_ERROR = f"무전 모듈을 불러오지 못했습니다: {error}"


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
        if run is None:
            return self._reject(503, _IMPORT_ERROR)
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            return self._reject(403, "같은 사이트에서 요청해 주세요.")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
            return self._reject(400, "모델 입력 형식을 확인해 주세요.")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._reject(400, "모델 입력 형식을 확인해 주세요.")
        if length < 1:
            return self._reject(400, "모델 입력 형식을 확인해 주세요.")
        if length > MAX_BODY:
            # 읽지 않은 본문이 남은 채 응답하면 Windows 등에서 클라이언트가 413을 받기 전에 연결이 끊긴다.
            # 제한된 크기까지만 버리고 응답한다. (Vercel은 4.5MB를 넘는 본문을 함수에 넘기기 전에 거절한다)
            self.rfile.read(min(length, DRAIN_MAX))
            return self._reject(413, "요청이 너무 큽니다.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._reject(400, "모델 입력을 읽을 수 없습니다.")
        if not isinstance(payload, dict) or not isinstance(payload.get("grid"), dict):
            return self._reject(400, "요청에 격자 정보(grid)가 필요합니다.")
        grid = payload.pop("grid")
        result = run(json.dumps(grid), json.dumps(payload))
        self._send(422 if "error" in result else 200, result)

    def _not_allowed(self):
        self.send_response(405)
        self.send_header("Allow", "POST")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        body = json.dumps({"error": "POST 요청이 필요합니다."}, ensure_ascii=False).encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_PUT = do_DELETE = do_PATCH = _not_allowed

    def log_message(self, format, *args):  # 요청 본문이 로그에 남지 않도록 기본 로그를 끈다
        pass
