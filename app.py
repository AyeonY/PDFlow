"""
PDFlow 실행 — python app.py

내 컴퓨터 안에서만 도는 작은 서버를 켜고, PDFlow 화면(web/ 폴더)을 앱 창으로 엽니다.
화면에서 PDF를 올리면 이 서버가 받아서 추출 엔진(pdflow.py)으로 읽고, 결과를 화면에 돌려줍니다.

  - 화면: web/index.html (편집기, 메모·목차·표 옆 패널, 워드·PDF·HTML·텍스트 저장)
  - PDF 읽기: pdflow.py (글자가 그림으로 저장된 PDF 복원까지)
  - 파일은 밖으로 나가지 않습니다. 서버는 127.0.0.1(이 컴퓨터)에서만 열립니다.

옵션:
  python app.py --port 8765      포트 정하기 (기본 8765, 쓰는 중이면 다음 번호)
  python app.py --no-browser     창을 자동으로 열지 않기
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pdflow

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"
MAX_PDF = 300 * 1024 * 1024  # 300MB

# 화면에서 보내는 기능 스위치 이름 -> pdflow.Options 이름
OPT_MAP = {
    "headerFooter": "remove_header_footer",
    "mergeLines": "merge_lines",
    "headings": "detect_headings",
    "tables": "extract_tables",
    "columns": "detect_columns",
    "spacing": "fix_spacing",
    "keepStyle": "keep_style",
    "images": "keep_images",
    "pageMarkers": "page_markers",
}

# 내보낼 수 있는 파일만 정해 둔다 (그 밖의 경로는 모두 404)
STATIC = {
    "/engine.js": (WEB / "engine.js", "text/javascript; charset=utf-8"),
    "/export.js": (WEB / "export.js", "text/javascript; charset=utf-8"),
    "/favicon.ico": (HERE / "pdflow.ico", "image/x-icon"),
}


def page_html() -> bytes:
    """화면 HTML. 웹판과 같은 파일을 쓰되, 파이썬판 표시를 넣고 브라우저용 PDF 읽기 도구(pdf.js)는 뺀다."""
    s = (WEB / "index.html").read_text(encoding="utf-8")
    s = re.sub(r'<script src="https://cdnjs\.cloudflare\.com/[^"]+"></script>\n?', "", s)
    s = s.replace('<script src="./engine.js"></script>', '<script>window.PDFLOW_PY = true;</script>\n<script src="./engine.js"></script>', 1)
    return s.encode("utf-8")


def to_options(raw: str) -> pdflow.Options:
    try:
        given = json.loads(raw) if raw else {}
    except ValueError:
        given = {}
    o = pdflow.Options()
    for k, attr in OPT_MAP.items():
        if k in given:
            setattr(o, attr, bool(given[k]))
    return o


LOCK = threading.Lock()  # 큰 PDF를 동시에 여러 개 읽지 않도록 한 번에 하나씩


class Handler(BaseHTTPRequestHandler):
    server_version = "PDFlow"

    def log_message(self, fmt, *args):  # 접속 기록은 화면에 찍지 않는다
        pass

    def _local_only(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost"):
            self.send_error(403)
            return False
        return True

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, data: dict):
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._local_only():
            return
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, page_html(), "text/html; charset=utf-8")
        elif path in STATIC and STATIC[path][0].exists():
            f, ctype = STATIC[path]
            self._send(200, f.read_bytes(), ctype)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._local_only():
            return
        url = urlparse(self.path)
        if url.path != "/api/extract":
            self.send_error(404)
            return
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            self._json(400, {"error": "PDF 파일이 비어 있어요."})
            return
        if size > MAX_PDF:
            self._json(413, {"error": "300MB보다 큰 PDF는 열 수 없어요."})
            return
        data = self.rfile.read(size)
        opts = to_options(parse_qs(url.query).get("opts", [""])[0])
        try:
            with LOCK:
                res = pdflow.extract(data, opts)
        except Exception as e:  # 암호가 걸렸거나 손상된 PDF 등
            msg = "암호가 걸린 PDF라서 열 수 없어요." if "password" in str(e).lower() or "encrypt" in str(e).lower() else "PDF 파일이 아니거나 손상되어 읽을 수 없어요."
            self._json(422, {"error": msg})
            return
        stats = {k: v for k, v in res.stats.items() if isinstance(v, (int, float))}
        self._json(200, {"html": pdflow.render_html_body(res.blocks), "stats": stats})


def open_window(url: str):
    """가능하면 Edge·Chrome의 '앱 창'(주소창 없는 창)으로, 안 되면 기본 브라우저로 연다."""
    if os.name == "nt":
        env = os.environ
        cands = [
            Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
            Path(env.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
            Path(env.get("ProgramFiles", r"C:\Program Files")) / "Google/Chrome/Application/chrome.exe",
            Path(env.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
            Path(env.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for exe in cands:
            if exe.is_file():
                try:
                    subprocess.Popen([str(exe), f"--app={url}", "--window-size=1440,900"])
                    return
                except OSError:
                    pass
    webbrowser.open(url)


def main():
    ap = argparse.ArgumentParser(description="PDFlow 화면 실행")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    if not (WEB / "index.html").exists():
        sys.exit("web/index.html 이 없어요. PDFlow 폴더를 통째로 풀어 주세요.")

    server = None
    for port in range(args.port, args.port + 20):  # 같은 포트를 쓰면 브라우저 자동 저장이 이어진다
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        sys.exit("빈 포트를 찾지 못했어요. --port 로 다른 번호를 지정해 주세요.")

    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print("PDFlow 가 켜졌어요:", url)
    print("이 창을 닫으면 PDFlow 도 꺼져요.")
    if not args.no_browser:
        threading.Timer(0.5, open_window, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
