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
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import skill_pipeline
from .ai_import import (
    AIError,
    AIImportError,
    AISettingsError,
    apply_proposal,
    chat_with_ai,
    clear_ai_api_keys,
    load_ai_settings,
    ocr_image,
    peek_proposal,
    pop_proposal,
    public_ai_settings,
    reinsert_proposal,
    save_ai_settings,
    store_proposal,
    test_connection,
    update_proposal,
)
from .config import ConfigError
from .custom_skills import CustomSkillError
from . import equipment
from .equipment_data import (
    discard as equipment_discard,
    equip as equipment_equip,
    forge as equipment_forge,
    load_state as equipment_load_state,
    public_payload as equipment_public_payload,
    save_state as equipment_save_state,
    set_forge_slot as equipment_set_forge_slot,
    unequip as equipment_unequip,
)
from .music_library import (
    MUSIC_DIR,
    MusicLibraryError,
    import_music_file,
    list_music_files,
    load_music_file,
    music_directory,
)
from .playlist_library import (
    PlaylistLibraryError,
    add_songs,
    create_playlist,
    delete_playlist,
    list_playlists,
    pin_playlist,
    remove_songs,
    update_playlist,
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
    # v5.39：提案冒烟与测试文件实跑（数据副本子进程）。
    "/api/ai/smoke",
    "/api/ai/test-run",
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
    # v5.22：下载源标注（Gitee / GitHub），apply_from_github 择优后写入。
    "source": "",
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

    def set_download_source(self, source: str) -> None:
        with _UPDATE_LOCK:
            _UPDATE_STATE["source"] = str(source)


# v5.19 更新握手 flag（与 reload_server 相同名字；放仓库根，.gitignore 已忽略）。
_HOLD_FLAG = PROJECT_ROOT.parent / "update_hold.flag"
_RESTART_FLAG = PROJECT_ROOT.parent / "update_restart.flag"
_RESPAWN_ENV = "BATTLE_ARENA_WEB_RESPAWN"


def _respawn_args(host: str, port: int) -> list[str]:
    """非守护模式下更新成功后的继任进程命令行（不带 --open，页面已开着）。"""

    return [
        sys.executable, "-X", "utf8", "-m", "battle_arena", "web",
        "--host", host, "--port", str(port),
    ]


def _wait_port_free(port: int, timeout: float = 15.0) -> bool:
    """等待端口释放（继任进程与尚未退尽的旧进程抢端口）。"""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", port))
            except OSError:
                time.sleep(0.3)
                continue
        return True
    return False


def _respawn_web_server(host: str, port: int) -> None:
    """非守护模式：拉起继任进程后退出当前进程（在线更新完成，v5.19）。"""

    env = {**os.environ, _RESPAWN_ENV: "1"}
    try:
        subprocess.Popen(
            _respawn_args(host, port),
            cwd=str(PROJECT_ROOT.parent),
            env=env,
        )
    except OSError as exc:  # pragma: no cover - 拉起失败保留旧进程供诊断
        print(f"更新后自动重启失败（{exc}）——请手动重启网页服务。")
        return
    print("在线更新完成，正在重启网页服务……")
    os._exit(0)


def _run_github_update() -> None:
    from . import app_update

    progress = _WebProgressCollector()
    daemon_mode = os.environ.get("BATTLE_ARENA_WEB_DAEMON") == "1"
    try:
        os.chdir(PROJECT_ROOT.parent)  # Windows：防 cwd 锁住待 rename 的目录
        # v5.19 握手：更新期间告诉守护「暂缓重启」（换码 + 本地数据回填
        # 进行中被打断会丢养成数据）。
        try:
            _HOLD_FLAG.write_text("", encoding="utf-8")
        except OSError:
            pass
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
                else "更新成功，正在重启……"
            )
    except Exception as exc:  # noqa: BLE001 - message 直显给用户
        with _UPDATE_LOCK:
            _UPDATE_STATE["ok"] = False
            _UPDATE_STATE["message"] = str(exc) or exc.__class__.__name__
    finally:
        success = bool(_UPDATE_STATE.get("ok")) and bool(
            _UPDATE_STATE.get("restart_required")
        )
        try:
            if success and daemon_mode:
                # 守护模式：请求守护精确重启一次（写在删 hold 之前，保证
                # 无空窗——守护不会在两个 flag 都不在时重启）。
                try:
                    _RESTART_FLAG.write_text("", encoding="utf-8")
                except OSError:
                    pass
            _HOLD_FLAG.unlink(missing_ok=True)
        finally:
            with _UPDATE_LOCK:
                _UPDATE_STATE["running"] = False
            if success and not daemon_mode:
                # 非守护模式：延迟让页面拿到终态，再拉继任进程自退。
                host, port = _server_bind_address()
                if host is not None:
                    threading.Timer(
                        1.5, _respawn_web_server, args=(host, port)
                    ).start()


def _server_bind_address() -> tuple[str | None, int]:
    """当前服务监听的 (host, port)；取不到时 host 为 None（放弃自重启）。"""

    server = globals().get("_SERVING_SERVER")
    if server is None:
        return None, 0
    try:
        host, port = server.server_address[:2]
    except Exception:  # noqa: BLE001 - 地址不可读时放弃
        return None, 0
    return (str(host) or "127.0.0.1"), int(port)


# v5.19：/api/update/check 的 5 分钟缓存（开发树结果不缓存）。
_UPDATE_CHECK_TTL = 300.0
_UPDATE_CHECK_LOCK = threading.Lock()
_UPDATE_CHECK_CACHED: dict[str, Any] | None = None
_UPDATE_CHECK_CACHED_AT = 0.0


def _update_check_cache() -> dict[str, Any] | None:
    global _UPDATE_CHECK_CACHED, _UPDATE_CHECK_CACHED_AT
    with _UPDATE_CHECK_LOCK:
        if _UPDATE_CHECK_CACHED is None:
            return None
        if time.monotonic() - _UPDATE_CHECK_CACHED_AT > _UPDATE_CHECK_TTL:
            return None
        return dict(_UPDATE_CHECK_CACHED)


def _store_update_check_cache(result: dict[str, Any]) -> None:
    global _UPDATE_CHECK_CACHED, _UPDATE_CHECK_CACHED_AT
    if result.get("dev_tree") or not result.get("ok"):
        # 开发树每次现查（不打网络）；失败不缓存（重试要能立即生效）。
        return
    with _UPDATE_CHECK_LOCK:
        _UPDATE_CHECK_CACHED = dict(result)
        _UPDATE_CHECK_CACHED_AT = time.monotonic()


def _clear_update_check_cache() -> None:
    """渠道切换后不得继续展示上一渠道的五分钟缓存。"""

    global _UPDATE_CHECK_CACHED, _UPDATE_CHECK_CACHED_AT
    with _UPDATE_CHECK_LOCK:
        _UPDATE_CHECK_CACHED = None
        _UPDATE_CHECK_CACHED_AT = 0.0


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
        if path == "/api/equipment":
            # v5.33 装备库（顶栏「库藏」）：本地装备数据的只读总览。
            data_dir = self.catalog.data_dir
            try:
                state = equipment_load_state(data_dir=data_dir)
                payload = equipment_public_payload(
                    state,
                    catalog=equipment.load_catalog(data_dir=data_dir),
                    skills=equipment.load_skills(data_dir=data_dir),
                )
            except (ConfigError, OSError, ValueError) as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self._send_json({"ok": True, **payload})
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
        if path == "/api/playlists":
            try:
                playlists = list_playlists(data_dir=self.catalog.data_dir)
            except PlaylistLibraryError as exc:
                self._send_json(_error_response(exc), status=400)
                return
            self._send_json({"ok": True, "playlists": playlists})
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

            # v5.19：本地版本信息（版本号 + 更新说明 + 时间），纯离线。
            version = app_update.local_version_info(PROJECT_ROOT)
            self._send_json(
                {"ok": True, "version": version, "web_mode": True}
            )
            return
        if path == "/api/update/check":
            from . import app_update

            # v5.19：统一更新检查（打开时的自动弹窗数据源）。结果缓存 5 分钟
            # （同机多页签共享，省 GitHub 未认证限额）；出错返回 HTTP 200 +
            # ok=False（与 /api/update/ping 同风格，前端静默处理）。
            cached = _update_check_cache()
            if cached is not None:
                self._send_json(cached)
                return
            try:
                result = app_update.check_for_update(PROJECT_ROOT)
            except Exception as exc:  # noqa: BLE001
                result = {"ok": False, "error": str(exc)}
            _store_update_check_cache(result)
            self._send_json(result)
            return
        if path == "/api/update/ping":
            from . import app_update

            try:
                # v5.22：?target=gitee 测 Gitee 下载通道（缺省 GitHub）。
                query = parse_qs(urlparse(self.path).query)
                target = (query.get("target") or [""])[0].strip().lower()
                if target == "gitee":
                    result = app_update.ping_gitee()
                else:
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
                    source="",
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
            "/api/playlists",
            "/api/tuo",
            "/api/equipment",
            "/api/update/channel",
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
            if path == "/api/update/channel":
                from . import app_update

                try:
                    channel = app_update.write_update_channel(
                        PROJECT_ROOT, payload.get("channel")
                    )
                except (OSError, ValueError) as exc:
                    raise ValueError(f"保存更新渠道失败：{exc}") from exc
                _clear_update_check_cache()
                result = {"ok": True, "channel": channel}
            elif path == "/api/ai/settings":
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
                    # v5.39：skill 目录缺失时在提案上标注降级。
                    if outcome.get("prompt_degraded"):
                        parsed["skill_files_missing"] = True
                    if parsed.get("kind") == "skill":
                        problems = skill_pipeline.skill_proposal_problems(
                            parsed
                        )
                        parsed["validation"] = {
                            "ok": not problems,
                            "problems": problems,
                        }
                    else:
                        # 武将提案沿用 create_general 写入时的既有校验路径。
                        parsed["validation"] = {"ok": True, "problems": []}
                    token = store_proposal(parsed)
                    result = {
                        "ok": True,
                        "action": "create",
                        "message": parsed.get("message") or "解析完成。",
                        "proposal_id": token,
                        "proposal": parsed,
                        "usage": usage,
                        "auto_fix": outcome.get("auto_fix"),
                    }
                else:
                    result = {"ok": True, **parsed, "usage": usage}
            elif path == "/api/ai/smoke":
                # v5.39：用提案战法自动构造全内联阵容冒烟；不读写数据文件。
                token = str(payload.get("proposal_id") or "")
                proposal = peek_proposal(token)
                if proposal.get("kind") != "skill":
                    raise AIImportError("只有战法提案可以冒烟")
                raw_seeds = payload.get("seeds")
                if (
                    isinstance(raw_seeds, bool)
                    or not isinstance(raw_seeds, (int, float))
                ):
                    raw_seeds = 20
                seeds = max(1, min(int(raw_seeds), 200))
                smoke = skill_pipeline.smoke_proposal(
                    proposal.get("skill") or {}, seeds=seeds
                )
                proposal["smoke"] = smoke
                update_proposal(token, proposal)
                result = {"ok": True, "proposal_id": token, "smoke": smoke}
            elif path == "/api/ai/test-run":
                # v5.39：AI 生成的测试文件写进临时数据副本，子进程实跑。
                token = str(payload.get("proposal_id") or "")
                proposal = peek_proposal(token)
                if not proposal.get("test_file"):
                    raise AIImportError(
                        "提案没有 test_file（测试文件），无法实跑"
                    )
                outcome = skill_pipeline.run_ai_test_file(proposal, token)
                proposal["test_run"] = outcome
                update_proposal(token, proposal)
                result = {
                    "ok": True,
                    "proposal_id": token,
                    "test_run": outcome,
                }
            elif path == "/api/ai/import":
                token = str(payload.get("proposal_id") or "")
                proposal = pop_proposal(token)

                def _reject(message: str) -> None:
                    # 门禁拒绝时把提案放回，用户补跑冒烟 / 测试后可再试。
                    reinsert_proposal(token, proposal)
                    raise AIImportError(message)

                test_path_written = None
                if proposal.get("kind") == "skill":
                    problems = skill_pipeline.skill_proposal_problems(proposal)
                    if problems:
                        _reject("导入前校验未通过：" + "；".join(problems))
                    smoke = proposal.get("smoke") or {}
                    if not smoke.get("ok"):
                        reasons = "；".join(smoke.get("errors") or [])
                        _reject(
                            "冒烟未运行或未通过，已拒绝写入。"
                            + (f"原因：{reasons}" if reasons else "")
                            + "请先在本页运行冒烟。"
                        )
                    test_file = proposal.get("test_file") or {}
                    if test_file:
                        test_run = proposal.get("test_run") or {}
                        if not test_run.get("ok"):
                            reasons = "；".join(test_run.get("errors") or [])
                            _reject(
                                "测试文件未通过实跑，已拒绝写入。"
                                + (f"原因：{reasons}" if reasons else "")
                                + "请先点「运行测试」并让全部用例通过。"
                            )
                        # 先确认测试文件可写，避免数据写入后测试落盘失败。
                        filename = skill_pipeline._test_module_for(proposal)[0]
                        target = (
                            skill_pipeline.repo_tests_dir() / filename
                        )
                        if target.exists():
                            _reject(
                                f"tests/{filename} 已存在，未覆盖；"
                                "请先处理同名测试文件"
                            )
                new_catalog, updated = apply_proposal(
                    proposal, self._reload_catalog()
                )
                self.server.catalog = new_catalog
                if proposal.get("kind") == "skill" and proposal.get("test_file"):
                    filename = skill_pipeline._test_module_for(proposal)[0]
                    test_path_written = skill_pipeline.write_test_file_to_repo(
                        filename, proposal["test_file"].get("content") or ""
                    )
                result = {
                    "ok": True,
                    "kind": proposal["kind"],
                    "destination": proposal["destination"],
                    "item": updated,
                    "test_file": (
                        str(test_path_written) if test_path_written else None
                    ),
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
            elif path == "/api/playlists":
                action = payload.get("action")
                data_dir = self.catalog.data_dir
                music_dir = self.server.music_dir  # type: ignore[attr-defined]
                if action == "create":
                    source = payload.get("playlist", payload)
                    if not isinstance(source, dict):
                        raise PlaylistLibraryError("playlist 必须是对象")
                    outcome = create_playlist(
                        source.get("title"),
                        description=source.get("description", ""),
                        mode=source.get("mode", "loop"),
                        songs=source.get("songs"),
                        pinned=source.get("pinned", False),
                        data_dir=data_dir,
                        music_dir=music_dir,
                    )
                elif action == "update":
                    source = payload.get("playlist")
                    if source is None:
                        source = payload
                    elif isinstance(source, dict):
                        source = {**payload, **source}
                    else:
                        raise PlaylistLibraryError("playlist 必须是对象")
                    playlist_id = source.get(
                        "id", source.get("playlist_id")
                    )
                    changes = {
                        key: source[key]
                        for key in (
                            "title",
                            "description",
                            "mode",
                            "songs",
                            "pinned",
                        )
                        if key in source
                    }
                    outcome = update_playlist(
                        playlist_id,
                        **changes,
                        data_dir=data_dir,
                        music_dir=music_dir,
                    )
                elif action == "pin":
                    outcome = pin_playlist(
                        payload.get("id", payload.get("playlist_id")),
                        data_dir=data_dir,
                    )
                elif action == "delete":
                    outcome = delete_playlist(
                        payload.get("id", payload.get("playlist_id")),
                        data_dir=data_dir,
                    )
                elif action == "add-songs":
                    outcome = add_songs(
                        payload.get("id", payload.get("playlist_id")),
                        payload.get("songs"),
                        data_dir=data_dir,
                        music_dir=music_dir,
                    )
                elif action == "remove-songs":
                    outcome = remove_songs(
                        payload.get("id", payload.get("playlist_id")),
                        payload.get("songs"),
                        data_dir=data_dir,
                        music_dir=music_dir,
                    )
                else:
                    raise PlaylistLibraryError(
                        "action 必须是 create、update、pin、delete、add-songs "
                        "或 remove-songs"
                    )
                result = {"ok": True, **outcome}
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
            elif path == "/api/equipment":
                # v5.33 装备库：forge / set-forge-slot / equip / unequip / discard。
                action = payload.get("action")
                data_dir = self.catalog.data_dir
                state = equipment_load_state(data_dir=data_dir)
                uids: list[str] = []
                forge_outcome: dict[str, Any] | None = None
                if action == "forge":
                    forge_outcome, uids = equipment_forge(
                        state,
                        payload.get("type"),
                        catalog=equipment.load_catalog(data_dir=data_dir),
                        skills=equipment.load_skills(data_dir=data_dir),
                    )
                elif action == "set-forge-slot":
                    uids = equipment_set_forge_slot(
                        state, payload.get("type"), payload.get("item_id")
                    )
                elif action == "equip":
                    uids = equipment_equip(
                        state,
                        payload.get("item_id"),
                        payload.get("uid"),
                        generals=self.catalog.generals_by_uid,
                    )
                elif action == "unequip":
                    uids = equipment_unequip(state, payload.get("item_id"))
                elif action == "discard":
                    uids = equipment_discard(state, payload.get("item_id"))
                else:
                    raise ConfigError(
                        "action 必须是 forge、set-forge-slot、equip、"
                        "unequip 或 discard"
                    )
                equipment_save_state(state, data_dir=data_dir)
                # 写后重载目录（generals 条目由任务包 C 补 equipment_bonuses）：
                # _reload_catalog 固定读默认 DATA_DIR，回填实例 data 目录，
                # 避免多实例 / 测试的临时 data 目录被改道。
                new_catalog = self._reload_catalog()
                new_catalog.data_dir = data_dir
                self.server.catalog = new_catalog
                result = {
                    "ok": True,
                    **equipment_public_payload(
                        state,
                        catalog=equipment.load_catalog(data_dir=data_dir),
                        skills=equipment.load_skills(data_dir=data_dir),
                    ),
                    "generals": [
                        new_catalog.generals_by_uid[uid]
                        for uid in uids
                        if uid in new_catalog.generals_by_uid
                    ],
                }
                if forge_outcome is not None:
                    result["outcome"] = forge_outcome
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


# serve() 把当前 server 记到这里：在线更新成功后非守护模式的自重启需要
# 监听地址（v5.19）。
_SERVING_SERVER: ThreadingHTTPServer | None = None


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
    # v5.19：自重启拉起的继任进程——旧进程可能尚未完全退出，先等端口释放
    # （create_server 的 bind 不设 REUSEADDR，立刻绑会撞旧进程）。
    if os.environ.get("BATTLE_ARENA_WEB_RESPAWN") == "1" and port:
        _wait_port_free(port)
    try:
        catalog = load_catalog()
        server = create_server(host, port, catalog=catalog)
    except OSError as exc:
        print(f"启动失败：{exc}")
        return 1
    except Exception as exc:  # pragma: no cover - 数据损坏时给出可读错误
        print(f"启动失败：{exc}")
        return 1

    global _SERVING_SERVER
    _SERVING_SERVER = server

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

