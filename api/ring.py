"""Vercel 함수 /api/ring: 마지막 확인 위치로 Ring(거리 기반) 확률 지도를 계산한다.

개발 서버(vite.config.ts)가 `app.ring_preview`를 부르던 것과 같은 계산을 배포 환경에서 한다. 계산은
backend/app/ring_preview.py가 하고, 이 파일은 HTTP 요청을 받아 넘겨 주는 얇은 껍데기다(api/radio.py와 같은 방식).

요청: POST /api/ring, JSON 본문 {"grid": 프런트엔드 gridManifest(analysisGrid) 결과, "point": [x, y](격자 좌표계 m)}.
응답: 성공 200, 입력 오류 422 {"error": "..."}, 그 밖의 형식 오류 400, 허용하지 않는 요청 403·405, 너무 큼 413.
20km 격자(400만 셀)의 셀 번호를 그대로 보내면 Vercel 응답 한도(4.5MB)를 넘으므로 zlib으로 압축해
`cell_indices_zlib`(base64)로 보낸다. 화면이 풀어서 개발 서버 응답과 같은 `cell_indices`로 읽는다.
서버에는 아무것도 저장하지 않는다.
"""
import base64
import json
import math
import sys
import zlib
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse

MAX_BODY = 8 * 1024  # 격자 정보와 좌표 한 쌍이면 충분하다
DRAIN_MAX = 1024 * 1024  # 413으로 거절할 때 버릴 본문의 최대 크기
MAX_CELLS = 4_000_000  # 등록된 20km·10m 격자(2000 × 2000)까지만 계산한다


def _find_backend():
    here = Path(__file__).resolve()
    for base in (here.parents[2], here.parents[1], Path.cwd()):
        if (base / "backend" / "app" / "ring_preview.py").is_file():
            return base / "backend"
    return None


_BACKEND = _find_backend()
_IMPORT_ERROR = ""
ring_preview = None
if _BACKEND is None:
    _IMPORT_ERROR = "backend/app 코드를 찾지 못했습니다. Vercel 프로젝트의 Root Directory와 포함 파일 설정을 확인해 주세요."
else:
    if str(_BACKEND) not in sys.path:
        sys.path.insert(0, str(_BACKEND))
    try:
        from app.ring_preview import ring_preview  # noqa: E402
    except ImportError as error:  # numpy 등 의존성이 빠졌을 때
        _IMPORT_ERROR = f"Ring 모듈을 불러오지 못했습니다: {error}"


def check_input(payload):
    """격자와 위치를 확인한다. 문제가 있으면 화면에 보여 줄 문장을, 없으면 None을 돌려준다."""
    grid, point = payload.get("grid"), payload.get("point")
    if not isinstance(grid, dict) or not isinstance(grid.get("grid_id"), str) or not grid["grid_id"]:
        return "격자 정보를 확인해 주세요."
    rows, columns = grid.get("rows"), grid.get("columns")
    if type(rows) is not int or type(columns) is not int or rows < 1 or columns < 1 or rows * columns > MAX_CELLS:
        return "격자 크기를 확인해 주세요."
    if (not isinstance(point, list) or len(point) != 2 or
            not all(type(value) in (int, float) and math.isfinite(value) for value in point)):
        return "분석 범위 안에서 위치를 선택해 주세요."
    return None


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
        if ring_preview is None:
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
            self.rfile.read(min(length, DRAIN_MAX))  # api/radio.py와 같은 이유로 본문을 버린 뒤 응답한다
            return self._reject(413, "요청이 너무 큽니다.")
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._reject(400, "모델 입력을 읽을 수 없습니다.")
        if not isinstance(payload, dict):
            return self._reject(400, "모델 입력 형식을 확인해 주세요.")
        problem = check_input(payload)
        if problem:
            return self._reject(422, problem)
        try:
            result = ring_preview(payload["grid"], tuple(float(value) for value in payload["point"]))
        except (ValueError, KeyError, TypeError) as error:
            outside = "outside" in str(error)
            return self._reject(422, "분석 범위 안에서 위치를 선택해 주세요." if outside else "격자 정보를 확인해 주세요.")
        indices = base64.b64decode(result.pop("cell_indices"))
        result["cell_indices_zlib"] = base64.b64encode(zlib.compress(indices, 6)).decode("ascii")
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

    def log_message(self, format, *args):  # 요청 본문이 로그에 남지 않도록 기본 로그를 끈다
        pass
