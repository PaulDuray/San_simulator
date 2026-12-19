# -*- coding:utf-8 -*-
"""web_server - 网页端 HTTP 服务（仅标准库）。

启动：
    python -m battle_arena web --port 8000
"""

from __future__ import annotations

import json
import mimetypes
import os
import socket
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .ai_import import (
    AIError,
    AIImportError,
    AISettingsError,
    apply_proposal,
    chat_with_ai,
    clear_ai_api_keys,
    load_ai_settings,
    ocr_image,
    pop_proposal,
    public_ai_settings,
    save_ai_settings,
    store_proposal,
    test_connection,
)
from .config import ConfigError
from .custom_skills import CustomSkillError
from .music_library import (
    MUSIC_DIR,
    MusicLibraryError,
    import_music_file,
    list_music_files,
    load_music_file,
    music_directory,
)
from .team_data import (
    TeamDataError,
    create_team,
    delete_team,
    list_teams,
    public_team,
    update_team,
)
from .tuo_data import TuoDataError
from .web_data import (
    WebCatalog,
    create_tuo_skill,
    delete_portrait,
    library_payload,
    list_portraits,
    load_catalog,
    load_portrait_file,
    run_web_battle,
    save_portrait,
    select_portrait,
    set_skin_flag,
    set_troop_treasure,
    set_inherent_skill_choice,
    update_general,
    update_general_config,
)

WEB_ROOT = Path(__file__).resolve().parent / "web"
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_AI_BODY_BYTES = 8 * 1024 * 1024
MAX_MUSIC_BODY_BYTES = 64 * 1024 * 1024
AI_POST_PATHS = {
    "/api/ai/settings",
    "/api/ai/test",
    "/api/ai/ocr",
    "/api/ai/chat",
    "/api/ai/clear-keys",
    "/api/ai/import",
}
PORTRAIT_POST_PATHS = {
    "/api/general/portrait",
    "/api/general/portrait/delete",
    "/api/general/portrait/select",
}
SKIN_FLAG_POST_PATHS = {"/api/general/skin-flag"}
INHERENT_CHOICE_POST_PATHS = {"/api/general/inherent-choice"}

# v5.06：网页端 GitHub 在线更新（PC 无桥时与手机同一套 app_update 管线）。
# code_root = 仓库根/battle_arena 项目目录（general_data 等都在其 data/ 下）。
PROJECT_ROOT = Path(__file__).resolve().parents[1]
_UPDATE_LOCK = threading.Lock()
_UPDATE_STATE: dict[str, Any] = {
    "running": False,
    "stage": "",
    "done": 0,
    "total": 0,
    "ok": None,
    "message": "",
    "restart_required": False,
    "already_latest": False,
}


def _update_snapshot() -> dict[str, Any]:
    with _UPDATE_LOCK:
        return dict(_UPDATE_STATE)


class _WebProgressCollector:
    """apply_from_github(progress=…) 的收集器：写入模块级状态供轮询。"""

    def report(self, stage: str, done: int, total: int) -> None:
        with _UPDATE_LOCK:
            _UPDATE_STATE["stage"] = stage
            _UPDATE_STATE["done"] = done
            _UPDATE_STATE["total"] = total


def _run_github_update() -> None:
    from . import app_update

    progress = _WebProgressCollector()
    try:
        os.chdir(PROJECT_ROOT.parent)  # Windows：防 cwd 锁住待 rename 的目录
        result = app_update.apply_from_github(PROJECT_ROOT, progress=progress)
        with _UPDATE_LOCK:
            _UPDATE_STATE["ok"] = bool(result.get("ok"))
            _UPDATE_STATE["already_latest"] = bool(
                result.get("already_latest")
            )
            _UPDATE_STATE["restart_required"] = bool(
                result.get("restart_required")
            )
            _UPDATE_STATE["message"] = (
                # v5.07：版本一致时 app_update 直接返回，不下载
                "本地已是最新版本，无需更新"
                if result.get("already_latest")
                else "更新成功，请重启网页服务生效"
            )
    except Exception as exc:  # noqa: BLE001 - message 直显给用户
        with _UPDATE_LOCK:
            _UPDATE_STATE["ok"] = False
            _UPDATE_STATE["message"] = str(exc) or exc.__class__.__name__
    finally:
        with _UPDATE_LOCK:
            _UPDATE_STATE["running"] = False


class ArenaHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        *,
        catalog: WebCatalog,
        music_dir: str | Path | None = None,
    ) -> None:
        self.catalog = catalog
        self.music_dir = Path(music_dir) if music_dir is not None else MUSIC_DIR
        super().__init__(server_address, handler)


class ArenaRequestHandler(BaseHTTPRequestHandler):
    server_version = "BattleArenaWeb/1.0"

    @property
    def catalog(self) -> WebCatalog:
        return self.server.catalog  # type: ignore[attr-defined]

    def _reload_catalog(self) -> WebCatalog:
        catalog = load_catalog(force=True)
        self.server.catalog = catalog  # type: ignore[attr-defined]
        return catalog

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[web] {self.address_string()} {format % args}")

    def do_GET(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        query = parse_qs(urlparse(self.path).query)
        if path == "/api/music":
            try:
                directory = music_directory(
                    self.server.music_dir  # type: ignore[attr-defined]
                )
                files = list_music_files(directory)
            except MusicLibraryError as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self._send_json(
                {"ok": True, "directory": str(directory), "files": files}
            )
            return
        if path == "/api/music/file":
            try:
                data, content_type = load_music_file(
                    (query.get("name") or [""])[0],
                    music_dir=self.server.music_dir,  # type: ignore[attr-defined]
                )
            except MusicLibraryError as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/portrait":
            # 立绘图片：/api/portrait?file=xxx.png
            try:
                data, content_type = load_portrait_file(
                    (query.get("file") or [""])[0]
                )
            except ConfigError as exc:
                self._send_json(
                    _error_response(exc), status=400
                )
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/portraits":
            try:
                result = list_portraits((query.get("uid") or [""])[0])
            except ConfigError as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self._send_json(result)
            return
        if path == "/api/health":
            catalog = self._reload_catalog()
            from .code_staleness import LOADED_AT, staleness_payload

            stale = staleness_payload()
            self._send_json(
                {
                    "ok": True,
                    "generals": len(catalog.generals),
                    "skills": len(catalog.skills),
                    "bonds": len(catalog.bonds),
                    # v5.17 守护刷新：daemon = 本进程是否由守护父进程拉起
                    # （前端仅在守护模式下轮询本接口，普通启动与手机端本地
                    # 服务不轮询）；server_started_epoch 是进程启动的秒级
                    # 时间戳，页面对比它检测重启——server_started_at 是
                    # HH:MM 文本且仅在代码过期时出现，不能用于检测。
                    "daemon": os.environ.get("BATTLE_ARENA_WEB_DAEMON") == "1",
                    "server_started_epoch": LOADED_AT,
                    "code_stale": stale is not None,
                    "server_started_at": stale["server_started_at"]
                    if stale is not None
                    else None,
                    "stale_files": stale["stale_files"] if stale is not None else [],
                }
            )
            return
        if path == "/api/library":
            self._send_json(
                {"ok": True, **library_payload(self._reload_catalog())}
            )
            return
        if path == "/api/teams":
            try:
                teams = [
                    public_team(team)
                    for team in list_teams(data_dir=self.catalog.data_dir)
                ]
            except TeamDataError as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self._send_json({"ok": True, "teams": teams})
            return
        if path == "/api/ai/settings":
            try:
                settings = load_ai_settings()
                self._send_json(
                    {"ok": True, **public_ai_settings(settings)}
                )
            except AIError as exc:
                self._send_json(_error_response(exc), status=400)
            return
        if path == "/api/version":
            from . import app_update

            version = app_update.read_version(PROJECT_ROOT)
            self._send_json(
                {"ok": True, "version": version, "web_mode": True}
            )
            return
        if path == "/api/update/ping":
            from . import app_update

            try:
                result = app_update.ping_github()
            except Exception as exc:  # noqa: BLE001
                self._send_json({"ok": False, "error": str(exc)}, status=200)
                return
            self._send_json({"ok": True, **result})
            return
        if path == "/api/update/status":
            snapshot = _update_snapshot()
            result = snapshot.pop("ok")  # 终态结果单列，避免与外层 ok 冲突
            self._send_json({"ok": True, **snapshot, "result": result})
            return
        if path.startswith("/api/"):
            self._send_json(
                {"ok": False, "error": f"未知 API：{path}"}, status=404
            )
            return
        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if path == "/api/music/import":
            query = parse_qs(urlparse(self.path).query, keep_blank_values=True)
            self._handle_music_import(query)
            return
        if path == "/api/music/open-folder":
            try:
                directory = music_directory(
                    self.server.music_dir  # type: ignore[attr-defined]
                )
                startfile = getattr(os, "startfile", None)
                if startfile is None:
                    raise MusicLibraryError("当前系统不支持打开音乐目录")
                # 目录只来自服务配置，不读取查询参数或请求体中的用户路径。
                startfile(str(directory))
            except (MusicLibraryError, OSError) as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self._send_json({"ok": True, "directory": str(directory)})
            return
        if path == "/api/update/github":
            # v5.06：网页端 GitHub 更新入口（幂等——进行中直接回当前状态）
            snapshot = _update_snapshot()
            if snapshot["running"]:
                self._send_json({"ok": True, "running": True})
                return
            with _UPDATE_LOCK:
                _UPDATE_STATE.update(
                    running=True,
                    stage="connecting",
                    done=0,
                    total=0,
                    ok=None,
                    message="",
                    restart_required=False,
                    already_latest=False,
                )
            threading.Thread(target=_run_github_update, daemon=True).start()
            self._send_json({"ok": True, "running": True})
            return
        if path not in (
            "/api/battle",
            "/api/general/update",
            "/api/general/config",
            "/api/general/troop-treasure",
            "/api/general/inherent-choice",
            "/api/teams",
            "/api/teams/delete",
            "/api/tuo",
            *AI_POST_PATHS,
            *PORTRAIT_POST_PATHS,
            *SKIN_FLAG_POST_PATHS,
        ):
            self._send_json(
                {"ok": False, "error": f"未知 API：{path}"}, status=404
            )
            return

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self._send_json(
                {"ok": False, "error": "缺少 Content-Length"}, status=400
            )
            return
        try:
            length = int(raw_length)
        except ValueError:
            self._send_json(
                {"ok": False, "error": "Content-Length 非法"}, status=400
            )
            return
        if length <= 0:
            self._send_json(
                {"ok": False, "error": "请求体不能为空"}, status=400
            )
            return
        body_limit = (
            MAX_AI_BODY_BYTES
            if path in AI_POST_PATHS
            or path in PORTRAIT_POST_PATHS
            or path in SKIN_FLAG_POST_PATHS
            else MAX_BODY_BYTES
        )
        if length > body_limit:
            self._send_json(
                {"ok": False, "error": "请求体过大"}, status=413
            )
            return

        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(
                {"ok": False, "error": f"JSON 解析失败：{exc}"}, status=400
            )
            return
        if not isinstance(payload, dict):
            self._send_json(
                {"ok": False, "error": "请求体必须是 JSON 对象"}, status=400
            )
            return

        try:
            if path == "/api/ai/settings":
                result = {"ok": True, **save_ai_settings(payload)}
            elif path == "/api/ai/clear-keys":
                result = {"ok": True, **clear_ai_api_keys()}
            elif path == "/api/ai/test":
                target = str(payload.get("target") or "").strip()
                result = test_connection(target, payload.get("settings"))
            elif path == "/api/ai/ocr":
                filename = str(payload.get("filename") or "upload")
                mime_type = str(payload.get("mime_type") or "")
                data_base64 = payload.get("data_base64")
                if not isinstance(data_base64, str):
                    raise AISettingsError("缺少图片数据")
                text = ocr_image(filename, mime_type, data_base64)
                result = {"ok": True, "text": text}
            elif path == "/api/ai/chat":
                messages = payload.get("messages")
                if not isinstance(messages, list):
                    raise AIImportError("messages 必须是数组")
                attachment_text = payload.get("attachment_text")
                if attachment_text:
                    if not isinstance(attachment_text, str):
                        raise AIImportError("attachment_text 必须是字符串")
                    last_user = next(
                        (
                            item for item in reversed(messages)
                            if isinstance(item, dict)
                            and item.get("role") == "user"
                        ),
                        None,
                    )
                    if last_user is None:
                        raise AIImportError("附件需要同时提供用户消息")
                    last_user["content"] = (
                        str(last_user.get("content") or "")
                        + "\n\n【上传文件识别文字】\n"
                        + attachment_text[:30_000]
                    )
                outcome = chat_with_ai(
                    load_ai_settings(),
                    messages,
                    self._reload_catalog(),
                )
                parsed = outcome["result"]
                usage = outcome.get("usage")
                if parsed.get("action") == "create":
                    token = store_proposal(parsed)
                    result = {
                        "ok": True,
                        "action": "create",
                        "message": parsed.get("message") or "解析完成。",
                        "proposal_id": token,
                        "proposal": parsed,
                        "usage": usage,
                    }
                else:
                    result = {"ok": True, **parsed, "usage": usage}
            elif path == "/api/ai/import":
                token = payload.get("proposal_id")
                proposal = pop_proposal(str(token or ""))
                new_catalog, updated = apply_proposal(
                    proposal, self._reload_catalog()
                )
                self.server.catalog = new_catalog
                result = {
                    "ok": True,
                    "kind": proposal["kind"],
                    "destination": proposal["destination"],
                    "item": updated,
                }
            elif path == "/api/general/portrait":
                result = save_portrait(payload)
                if result.get("general") is not None:
                    self.server.catalog = self._reload_catalog()
            elif path == "/api/general/portrait/delete":
                result = delete_portrait(payload)
                if result.get("general") is not None:
                    self.server.catalog = self._reload_catalog()
            elif path == "/api/general/portrait/select":
                result = select_portrait(payload)
                if result.get("general") is not None:
                    self.server.catalog = self._reload_catalog()
            elif path == "/api/general/skin-flag":
                result = set_skin_flag(payload)
                if result.get("general") is not None:
                    self.server.catalog = self._reload_catalog()
            elif path == "/api/general/update":
                new_catalog, updated = update_general(
                    payload, catalog=self._reload_catalog()
                )
                self.server.catalog = new_catalog
                result = {"ok": True, "general": updated}
            elif path == "/api/general/config":
                new_catalog, updated = update_general_config(
                    payload, catalog=self._reload_catalog()
                )
                self.server.catalog = new_catalog
                result = {"ok": True, "general": updated}
            elif path == "/api/general/troop-treasure":
                new_catalog, treasure_result = set_troop_treasure(
                    payload, catalog=self._reload_catalog()
                )
                self.server.catalog = new_catalog
                result = treasure_result
            elif path == "/api/general/inherent-choice":
                result = set_inherent_skill_choice(
                    payload, catalog=self._reload_catalog()
                )
                if result.get("general") is not None:
                    self.server.catalog = self._reload_catalog()
            elif path == "/api/teams":
                action = payload.get("action")
                if action == "create":
                    team = create_team(
                        payload.get("name"), data_dir=self.catalog.data_dir
                    )
                elif action == "update":
                    team = update_team(
                        payload.get("team"),
                        data_dir=self.catalog.data_dir,
                        catalog=self.catalog,
                    )
                else:
                    raise TeamDataError("action 必须是 create 或 update")
                result = {
                    "ok": True,
                    "team": public_team(team),
                    "teams": [
                        public_team(item)
                        for item in list_teams(data_dir=self.catalog.data_dir)
                    ],
                }
            elif path == "/api/teams/delete":
                team_id = delete_team(
                    payload.get("team_id"), data_dir=self.catalog.data_dir
                )
                result = {
                    "ok": True,
                    "team_id": team_id,
                    "teams": [
                        public_team(item)
                        for item in list_teams(data_dir=self.catalog.data_dir)
                    ],
                }
            elif path == "/api/tuo":
                # 战法拓印（v5.18）：自带战法 → b+100 的可携带拓版，
                # 独立存 tuo_skills.json / tuo_skill_config.json。
                if payload.get("action") != "create":
                    raise TuoDataError("action 必须是 create")
                new_catalog, skill = create_tuo_skill(
                    payload, catalog=self.catalog
                )
                self.server.catalog = new_catalog
                result = {
                    "ok": True,
                    "skill": skill,
                    "count": sum(
                        1
                        for item in new_catalog.skills
                        if item.get("group") == "tuo"
                    ),
                }
            else:
                result = run_web_battle(
                    payload, catalog=self._reload_catalog()
                )
        except (
            AIError,
            ConfigError,
            CustomSkillError,
            KeyError,
            ValueError,
            RuntimeError,
        ) as exc:
            self._send_json(_error_response(exc), status=400)
            return
        except Exception as exc:  # pragma: no cover - 防御未预期异常
            traceback.print_exc()
            self._send_json(
                _error_response(RuntimeError(f"服务器内部错误：{exc}")), status=500
            )
            return

        self._send_json(result)

    def _handle_music_import(self, query: dict[str, list[str]]) -> None:
        """处理原始音频字节；该端点不经过 JSON 请求体解析。"""

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            self._send_json(
                _error_response(ValueError("缺少 Content-Length")), status=400
            )
            return
        try:
            length = int(raw_length)
        except ValueError:
            self._send_json(
                _error_response(ValueError("Content-Length 非法")), status=400
            )
            return
        if length <= 0:
            self._send_json(
                _error_response(ValueError("请求体不能为空")), status=400
            )
            return
        if length > MAX_MUSIC_BODY_BYTES:
            self._send_json(
                _error_response(ValueError("音乐请求体过大，不能超过 64MB")),
                status=400,
            )
            return
        body = self.rfile.read(length)
        if len(body) != length:
            self._send_json(
                _error_response(ValueError("音乐请求体不完整")), status=400
            )
            return
        filename = (query.get("filename") or [""])[0]
        try:
            saved = import_music_file(
                filename,
                body,
                music_dir=self.server.music_dir,  # type: ignore[attr-defined]
            )
            directory = music_directory(
                self.server.music_dir  # type: ignore[attr-defined]
            )
            files = list_music_files(directory)
        except MusicLibraryError as exc:
            self._send_json(_error_response(exc), status=400)
            return
        self._send_json(
            {
                "ok": True,
                "file": saved["name"],
                "files": files,
                "directory": str(directory),
            }
        )

    def do_HEAD(self) -> None:  # noqa: N802
        path = unquote(urlparse(self.path).path)
        if path.startswith("/api/"):
            self._send_json(
                {"ok": False, "error": "不支持 HEAD"}, status=405
            )
            return
        self._serve_static(path, head_only=True)

    def _serve_static(self, path: str, *, head_only: bool = False) -> None:
        if path in ("/", "/index.html", "/generals", "/skills", "/ai"):
            relative = "index.html"
        else:
            relative = path.lstrip("/")
        if not relative or relative.endswith("/"):
            relative = "index.html"

        root = WEB_ROOT.resolve()
        target = (root / relative).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self._send_json(
                {"ok": False, "error": "非法路径"}, status=404
            )
            return
        if not target.is_file():
            self._send_json(
                {"ok": False, "error": f"文件不存在：{relative}"}, status=404
            )
            return

        content_type = (
            mimetypes.guess_type(str(target))[0]
            or "application/octet-stream"
        )
        if content_type.startswith("text/") or content_type in {
            "application/javascript",
            "application/json",
        }:
            content_type = f"{content_type}; charset=utf-8"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _send_json(self, payload: dict, *, status: int = 200) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)


def _error_text(exc: BaseException) -> str:
    if exc.args:
        return str(exc.args[0])
    return str(exc)


def _error_response(exc: BaseException) -> dict:
    """错误响应；后端代码在服务启动后被更新时并入过期提示（2026-11-26）。"""

    from .code_staleness import append_staleness, staleness_payload

    payload = {"ok": False, "error": append_staleness(_error_text(exc))}
    stale = staleness_payload()
    if stale is not None:
        payload["stale"] = True
        payload["stale_files"] = stale["stale_files"]
        payload["server_started_at"] = stale["server_started_at"]
    return payload


def resolve_port(explicit: int | None = None) -> int:
    """v5.06：按项目实例选端口段。

    显式端口直通（手机壳 8000、测试 0 均不受影响）；未指定时按仓库根目录名
    分段——根名以 ``-clone`` 结尾用 8700~9000（测试实例），否则 8300~8500
    （主项目）。段内逐端口 bind 试探（不设 REUSEADDR，测完即关），全占则
    按固定文案退出。
    """

    if explicit is not None:
        return explicit
    # 仓库根名判定（PROJECT_ROOT 本身叫 battle_arena，与包目录同名不可用）
    if PROJECT_ROOT.parent.name.endswith("-clone"):
        lo, hi = 8700, 9000
    else:
        lo, hi = 8300, 8500
    for port in range(lo, hi + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                continue
        return port
    print(f"计划的端口段（{lo}~{hi}）无可用端口，请清理后台进程再尝试运行程序")
    raise SystemExit(1)


def create_server(
    host: str = "127.0.0.1",
    port: int | None = None,
    *,
    catalog: WebCatalog | None = None,
    music_dir: str | Path | None = None,
) -> ArenaHTTPServer:
    return ArenaHTTPServer(
        (host, resolve_port(port)),
        ArenaRequestHandler,
        catalog=catalog or load_catalog(),
        music_dir=music_dir,
    )


def serve(
    host: str = "127.0.0.1",
    port: int | None = None,
    *,
    open_browser: bool = False,
) -> int:
    # v5.06b：CWD 移出项目目录（启动器/`python -m` 常以 battle_arena 为 CWD，
    # Windows 拒绝改名任何进程的 CWD 目录——在线更新换码 rename 会 WinError 32）。
    # 模块导入已完成，移动 CWD 不影响已加载代码与后续包内导入。
    try:
        os.chdir(PROJECT_ROOT.parent)
    except OSError:
        pass
    try:
        catalog = load_catalog()
        server = create_server(host, port, catalog=catalog)
    except OSError as exc:
        print(f"启动失败：{exc}")
        return 1
    except Exception as exc:  # pragma: no cover - 数据损坏时给出可读错误
        print(f"启动失败：{exc}")
        return 1

    actual_host, actual_port = server.server_address[:2]
    display_host = (
        "127.0.0.1" if actual_host in ("0.0.0.0", "::") else actual_host
    )
    url = f"http://{display_host}:{actual_port}/"
    print(
        "网页端已启动："
        f"{url}  "
        f"（{len(catalog.generals)} 武将 / {len(catalog.skills)} 自定义战法 / "
        f"{len(catalog.bonds)} 缘分）"
    )
    print("按 Ctrl+C 停止。")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止网页端……")
    finally:
        server.server_close()
    return 0

