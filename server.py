from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import platform
import posixpath
import re
import subprocess
import threading
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
VENDOR_DIR = APP_DIR / "vendor"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8421
APP_NAME = "Markdown Reader"
MAX_RECENT_DOCUMENTS = 10


def user_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "MarkdownReader"
    return Path.home() / ".markdown-reader"


DATA_DIR = user_data_dir()
STATE_PATH = DATA_DIR / "state.json"
ANNOTATIONS_PATH = DATA_DIR / "annotations.json"


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def file_id(path: Path) -> str:
    digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()
    return digest[:16]


def file_label(path: Path) -> str:
    return path.name or str(path)


def file_record(path: Path | None) -> dict[str, str]:
    if not path:
        return {"id": "", "path": "", "label": "", "exists": "false"}
    return {
        "id": file_id(path),
        "path": str(path),
        "label": file_label(path),
        "exists": str(path.exists() and path.is_file()).lower(),
    }


def normalize_recent_documents(paths: list[str], current_file: Path | None = None) -> list[Path]:
    recent_documents: list[Path] = []
    seen: set[str] = set()
    ordered_paths: list[str] = []
    if current_file:
        ordered_paths.append(str(current_file))
    ordered_paths.extend(paths)
    for raw_path in ordered_paths:
        if not raw_path:
            continue
        candidate = Path(raw_path).expanduser().resolve()
        key = str(candidate)
        if key in seen or not candidate.exists() or not candidate.is_file():
            continue
        seen.add(key)
        recent_documents.append(candidate)
        if len(recent_documents) >= MAX_RECENT_DOCUMENTS:
            break
    return recent_documents


def safe_json_load(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def sanitize_export_name(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", value.strip())
    return cleaned.strip("-") or "annotations"


@dataclass
class AppState:
    current_file: Path | None
    data_dir: Path
    recent_documents: list[Path]

    @property
    def annotations_path(self) -> Path:
        return ANNOTATIONS_PATH

    @property
    def state_path(self) -> Path:
        return STATE_PATH

    def current_file_record(self) -> dict[str, str]:
        return file_record(self.current_file)

    def recent_document_records(self) -> list[dict[str, str]]:
        return [file_record(path) for path in self.recent_documents]

    def touch_recent_document(self, path: Path) -> None:
        self.recent_documents = normalize_recent_documents([str(item) for item in self.recent_documents], current_file=path)

    def set_current_file(self, raw_path: str) -> Path:
        candidate = Path(raw_path).expanduser().resolve()
        if not candidate.exists() or not candidate.is_file():
            raise FileNotFoundError(raw_path)
        self.current_file = candidate
        self.touch_recent_document(candidate)
        self.save_state()
        return candidate

    def save_state(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(
            json.dumps(
                {
                    "last_document": str(self.current_file) if self.current_file else "",
                    "recent_documents": [str(path) for path in self.recent_documents],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def config(self) -> dict[str, Any]:
        return {
            "app_name": APP_NAME,
            "current_document": self.current_file_record(),
            "recent_documents": self.recent_document_records(),
            "storage_path": str(self.annotations_path),
            "state_path": str(self.state_path),
        }

    def require_current_file(self) -> Path:
        if not self.current_file or not self.current_file.exists() or not self.current_file.is_file():
            raise FileNotFoundError("No document selected")
        return self.current_file

    def load_annotations(self) -> dict[str, list[dict[str, Any]]]:
        return safe_json_load(self.annotations_path, {})

    def save_annotations(self, data: dict[str, list[dict[str, Any]]]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.annotations_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def export_annotations(self, export_format: str) -> tuple[str, str, str]:
        current_file = self.require_current_file()
        file_key = str(current_file)
        annotations = self.load_annotations()
        subset = {file_key: annotations.get(file_key, [])}
        base_name = sanitize_export_name(current_file.stem)
        if export_format == "json":
            return (
                json.dumps(
                    {
                        "document": file_key,
                        "generated_at": iso_now(),
                        "annotations": subset,
                    },
                    indent=2,
                ),
                "application/json; charset=utf-8",
                f"{base_name}-annotations.json",
            )
        if export_format == "markdown":
            lines = [
                f"# Annotation Export",
                "",
                f"- Document: `{file_key}`",
                f"- Generated: `{iso_now()}`",
                "",
            ]
            for path, items in subset.items():
                if not items:
                    continue
                lines.append(f"## {path}")
                lines.append("")
                for item in items:
                    lines.append(f"### {item['quote'][:80]}")
                    lines.append("")
                    lines.append(f"- Quote: {item['quote']}")
                    lines.append(f"- Comment: {item.get('comment') or 'No comment'}")
                    lines.append(f"- Created: `{item.get('created_at', '')}`")
                    lines.append("")
            return "\n".join(lines).strip() + "\n", "text/markdown; charset=utf-8", f"{base_name}-annotations.md"
        if export_format == "prompt":
            blocks = [
                "Review these markdown annotations and update the documents accordingly.",
                "",
                f"Document: {file_key}",
                "",
                "Instructions:",
                "- Treat each annotation as feedback on the referenced file and passage.",
                "- Preserve document intent and structure unless the comment implies a stronger edit.",
                "- If a comment is ambiguous, infer the smallest reasonable improvement.",
                "- Return a concise summary of the changes made per file.",
                "",
                "Annotations:",
                "",
            ]
            for path, items in subset.items():
                if not items:
                    continue
                blocks.append(f"File: {path}")
                for item in items:
                    blocks.append(f"- Quote: {item['quote']}")
                    blocks.append(f"  Comment: {item.get('comment') or 'No comment'}")
                blocks.append("")
            return "\n".join(blocks).strip() + "\n", "text/plain; charset=utf-8", f"{base_name}-agent-prompt.txt"
        raise ValueError(export_format)


def load_last_document() -> Path | None:
    state = safe_json_load(STATE_PATH, {})
    raw_path = state.get("last_document", "").strip()
    if not raw_path:
        return None
    candidate = Path(raw_path).expanduser().resolve()
    if not candidate.exists() or not candidate.is_file():
        return None
    return candidate


def load_recent_documents() -> list[Path]:
    state = safe_json_load(STATE_PATH, {})
    raw_items = state.get("recent_documents", [])
    if not isinstance(raw_items, list):
        raw_items = []
    last_document = load_last_document()
    return normalize_recent_documents([str(item) for item in raw_items if isinstance(item, str)], current_file=last_document)


def open_file_dialog_macos(initial_dir: Path | None) -> str:
    start_dir = initial_dir if initial_dir and initial_dir.exists() else Path.home()
    script = """
on run argv
  set initialPath to item 1 of argv
  try
    set initialFolder to POSIX file initialPath as alias
    set pickedFile to choose file with prompt "Open markdown file" default location initialFolder
  on error number -128
    return ""
  end try
  return POSIX path of pickedFile
end run
"""
    result = subprocess.run(
        ["osascript", "-e", script, str(start_dir)],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Could not open file picker")
    return result.stdout.strip()


def open_file_dialog_tk(initial_dir: Path | None) -> str:
    import tkinter as tk
    from tkinter import filedialog

    selection: dict[str, str] = {"path": ""}

    def pick() -> None:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            selection["path"] = filedialog.askopenfilename(
                title="Open markdown file",
                initialdir=str(initial_dir) if initial_dir else str(Path.home()),
                filetypes=[
                    ("Markdown files", "*.md *.markdown *.mdx"),
                    ("Text files", "*.txt"),
                    ("All files", "*.*"),
                ],
            )
        finally:
            root.destroy()

    if threading.current_thread() is threading.main_thread():
        pick()
    else:
        finished = threading.Event()
        error: list[BaseException] = []

        def run() -> None:
            try:
                pick()
            except BaseException as exc:  # pragma: no cover - defensive GUI wrapper
                error.append(exc)
            finally:
                finished.set()

        gui_thread = threading.Thread(target=run, daemon=True)
        gui_thread.start()
        finished.wait()
        if error:
            raise error[0]

    return selection["path"]


def open_file_dialog(initial_dir: Path | None) -> str:
    if platform.system() == "Darwin":
        return open_file_dialog_macos(initial_dir)
    return open_file_dialog_tk(initial_dir)


def build_server_state(file_path: str | None) -> AppState:
    current_file: Path | None = None
    if file_path:
        candidate = Path(file_path).expanduser().resolve()
        if not candidate.exists() or not candidate.is_file():
            raise FileNotFoundError(candidate)
        current_file = candidate
    else:
        current_file = load_last_document()
    state = AppState(current_file=current_file, data_dir=DATA_DIR, recent_documents=load_recent_documents())
    if current_file:
        state.touch_recent_document(current_file)
        state.save_state()
    return state


class ReaderHandler(SimpleHTTPRequestHandler):
    server: "ReaderServer"

    def safe_static_path(self, base_dir: Path, relative: str) -> str:
        candidate = (base_dir / relative).resolve()
        if candidate != base_dir and base_dir not in candidate.parents:
            return str(base_dir / "__missing__")
        return str(candidate)

    def parse_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        return json.loads(raw)

    def translate_path(self, path: str) -> str:
        parsed = urllib.parse.urlparse(path)
        clean_path = posixpath.normpath(urllib.parse.unquote(parsed.path))
        clean_path = clean_path.lstrip("/")
        if clean_path.startswith("vendor/"):
            relative = clean_path.removeprefix("vendor/")
            return self.safe_static_path(VENDOR_DIR.resolve(), relative)
        if clean_path in {"", "."}:
            clean_path = "index.html"
        return self.safe_static_path(STATIC_DIR.resolve(), clean_path)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        state = self.server.state
        if parsed.path == "/api/config":
            return self.respond_json(state.config())
        if parsed.path == "/api/file":
            try:
                file_path = state.require_current_file()
            except FileNotFoundError:
                return self.respond_error(HTTPStatus.NOT_FOUND, "No document selected")
            return self.respond_json(
                {
                    "path": str(file_path),
                    "content": file_path.read_text(encoding="utf-8"),
                    "updated_at": datetime.fromtimestamp(file_path.stat().st_mtime, tz=timezone.utc).isoformat(),
                }
            )
        if parsed.path == "/api/annotations":
            try:
                current_file = state.require_current_file()
            except FileNotFoundError:
                return self.respond_json({"annotations": []})
            annotations = state.load_annotations()
            return self.respond_json({"annotations": annotations.get(str(current_file), [])})
        if parsed.path == "/api/export":
            query = urllib.parse.parse_qs(parsed.query)
            export_format = query.get("format", ["markdown"])[0]
            try:
                content, content_type, filename = state.export_annotations(export_format)
            except FileNotFoundError:
                return self.respond_error(HTTPStatus.BAD_REQUEST, "No document selected")
            except ValueError:
                return self.respond_error(HTTPStatus.BAD_REQUEST, "Unsupported export format")
            return self.respond_content(content, content_type, filename)
        return super().do_GET()

    def do_POST(self) -> None:
        state = self.server.state
        if self.path == "/api/annotations":
            payload = self.parse_json_body()
            try:
                current_file = state.require_current_file()
            except FileNotFoundError:
                return self.respond_error(HTTPStatus.BAD_REQUEST, "No document selected")
            file_key = str(current_file)
            record = {
                "id": payload["id"],
                "path": file_key,
                "quote": payload["quote"],
                "comment": payload.get("comment", ""),
                "start": int(payload["start"]),
                "end": int(payload["end"]),
                "context_before": payload.get("context_before", ""),
                "context_after": payload.get("context_after", ""),
                "created_at": iso_now(),
            }
            annotations = state.load_annotations()
            items = [item for item in annotations.get(file_key, []) if item["id"] != record["id"]]
            items.append(record)
            items.sort(key=lambda item: (item["start"], item["created_at"]))
            annotations[file_key] = items
            state.save_annotations(annotations)
            return self.respond_json({"annotation": record}, status=HTTPStatus.CREATED)
        if self.path == "/api/pick-file":
            try:
                initial_dir = state.current_file.parent if state.current_file else Path.cwd()
                raw_path = open_file_dialog(initial_dir)
            except Exception:
                return self.respond_error(HTTPStatus.INTERNAL_SERVER_ERROR, "Could not open file picker")
            if not raw_path:
                return self.respond_json({"cancelled": True, "current_document": state.current_file_record()})
            try:
                current_file = state.set_current_file(raw_path)
            except FileNotFoundError:
                return self.respond_error(HTTPStatus.BAD_REQUEST, "Document not found")
            return self.respond_json(
                {
                    "cancelled": False,
                    "current_document": file_record(current_file),
                    "recent_documents": state.recent_document_records(),
                }
            )
        if self.path == "/api/open-document":
            payload = self.parse_json_body()
            try:
                current_file = state.set_current_file(payload.get("path", ""))
            except FileNotFoundError:
                return self.respond_error(HTTPStatus.BAD_REQUEST, "Document not found")
            return self.respond_json(
                {
                    "current_document": file_record(current_file),
                    "recent_documents": state.recent_document_records(),
                }
            )
        return self.respond_error(HTTPStatus.NOT_FOUND, "Route not found")

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/annotations":
            return self.respond_error(HTTPStatus.NOT_FOUND, "Route not found")
        try:
            current_file = self.server.state.require_current_file()
        except FileNotFoundError:
            return self.respond_error(HTTPStatus.BAD_REQUEST, "No document selected")
        query = urllib.parse.parse_qs(parsed.query)
        annotation_id = query.get("id", [""])[0]
        file_key = str(current_file)
        annotations = self.server.state.load_annotations()
        items = [item for item in annotations.get(file_key, []) if item["id"] != annotation_id]
        annotations[file_key] = items
        self.server.state.save_annotations(annotations)
        return self.respond_json({"deleted": annotation_id})

    def guess_type(self, path: str) -> str:
        if path.endswith(".js"):
            return "application/javascript; charset=utf-8"
        if path.endswith(".css"):
            return "text/css; charset=utf-8"
        return mimetypes.guess_type(path)[0] or "application/octet-stream"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def respond_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def respond_content(self, content: str, content_type: str, filename: str) -> None:
        body = content.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def respond_error(self, status: HTTPStatus, message: str) -> None:
        self.respond_json({"error": message}, status=status)


class ReaderServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], state: AppState) -> None:
        super().__init__(address, ReaderHandler)
        self.state = state


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Standalone markdown reader with persistent annotations.")
    parser.add_argument("--file", help="Markdown file to open on launch. Defaults to the last opened document.")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind host. Default: {DEFAULT_HOST}")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Bind port. Default: {DEFAULT_PORT}")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    state = build_server_state(args.file)
    server = ReaderServer((args.host, args.port), state)
    print(f"{APP_NAME} running at http://{args.host}:{args.port}")
    print(f"Document: {state.current_file or 'None selected'}")
    print(f"Annotations: {state.annotations_path}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
