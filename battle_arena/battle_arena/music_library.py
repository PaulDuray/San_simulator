# -*- coding:utf-8 -*-
"""本地音乐目录服务：仅处理文件名，读取与导入均限制在固定目录内。"""

from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

MUSIC_DIR = Path(__file__).resolve().parents[1] / "data" / "music"
SUPPORTED_MUSIC_TYPES = {
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
}
_IMPORT_LOCK = threading.Lock()


class MusicLibraryError(ValueError):
    """音乐文件名、路径或读写操作不合法。"""


def music_directory(music_dir: str | Path | None = None) -> Path:
    """创建并返回解析后的音乐目录；测试可传入临时目录。"""

    folder = Path(MUSIC_DIR if music_dir is None else music_dir)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        resolved = folder.resolve(strict=True)
        if not resolved.is_dir():
            raise MusicLibraryError("音乐路径不是目录")
        return resolved
    except MusicLibraryError:
        raise
    except (OSError, RuntimeError) as exc:
        raise MusicLibraryError(f"无法创建或访问音乐目录：{exc}") from exc


def _validated_name(filename: object) -> str:
    if not isinstance(filename, str):
        raise MusicLibraryError("音乐文件名必须是字符串")
    name = filename.strip()
    if not name or "\x00" in name:
        raise MusicLibraryError("非法的音乐文件名")
    path = Path(name)
    if (
        name in {".", ".."}
        or path.is_absolute()
        or bool(path.drive)
        or bool(path.root)
        or path.name != name
        or len(path.parts) != 1
        or "/" in name
        or "\\" in name
    ):
        raise MusicLibraryError("非法的音乐文件名")
    if path.suffix.lower() not in SUPPORTED_MUSIC_TYPES:
        raise MusicLibraryError("只支持 MP3 / OGG / WAV / M4A 音频")
    return name


def _resolve_inside(root: Path, name: str, *, strict: bool) -> Path:
    try:
        target = (root / name).resolve(strict=strict)
        target.relative_to(root)
        return target
    except FileNotFoundError as exc:
        raise MusicLibraryError(f"音乐文件不存在：{name}") from exc
    except ValueError as exc:
        raise MusicLibraryError("音乐文件路径超出音乐目录") from exc
    except (OSError, RuntimeError) as exc:
        raise MusicLibraryError(f"无法解析音乐文件路径：{exc}") from exc


def list_music_files(music_dir: str | Path | None = None) -> list[dict]:
    """按文件名 casefold 顺序列出支持的普通文件，不跟随目录逃逸链接。"""

    root = music_directory(music_dir)
    files: list[dict] = []
    try:
        candidates = list(root.iterdir())
    except OSError as exc:
        raise MusicLibraryError(f"无法读取音乐目录：{exc}") from exc
    for candidate in candidates:
        if candidate.suffix.lower() not in SUPPORTED_MUSIC_TYPES:
            continue
        try:
            resolved = _resolve_inside(root, candidate.name, strict=True)
            if not resolved.is_file():
                continue
            size = resolved.stat().st_size
        except (MusicLibraryError, OSError):
            # 手工放入的目录、坏链接及指向目录外的链接均不对外提供。
            continue
        files.append({"name": candidate.name, "size": size})
    files.sort(key=lambda item: (item["name"].casefold(), item["name"]))
    return files


def load_music_file(
    filename: object, *, music_dir: str | Path | None = None
) -> tuple[bytes, str]:
    """读取单个音乐文件，返回原始字节和固定 MIME。"""

    name = _validated_name(filename)
    root = music_directory(music_dir)
    target = _resolve_inside(root, name, strict=True)
    try:
        if not target.is_file():
            raise MusicLibraryError("音乐路径不是普通文件")
        return target.read_bytes(), SUPPORTED_MUSIC_TYPES[Path(name).suffix.lower()]
    except MusicLibraryError:
        raise
    except OSError as exc:
        raise MusicLibraryError(f"无法读取音乐文件：{exc}") from exc


def import_music_file(
    filename: object,
    data: bytes | bytearray | memoryview,
    *,
    music_dir: str | Path | None = None,
) -> dict:
    """以临时文件 + 原子替换导入；同名时生成新名称，旧文件不覆盖。"""

    name = _validated_name(filename)
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise MusicLibraryError("音乐内容必须是原始字节")
    payload = bytes(data)
    if not payload:
        raise MusicLibraryError("音乐内容不能为空")
    root = music_directory(music_dir)

    # ThreadingHTTPServer 可并发导入；锁内完成选名与替换，避免进程内竞写。
    with _IMPORT_LOCK:
        original = root / name
        _resolve_inside(root, name, strict=False)
        try:
            if original.exists() and original.is_dir():
                raise MusicLibraryError("音乐目标路径是目录")
            existing_names = {entry.name.casefold() for entry in root.iterdir()}
        except MusicLibraryError:
            raise
        except OSError as exc:
            raise MusicLibraryError(f"无法检查音乐目录：{exc}") from exc

        source = Path(name)
        candidate_name = name
        index = 1
        while (
            candidate_name.casefold() in existing_names
            or os.path.lexists(root / candidate_name)
        ):
            candidate_name = f"{source.stem} ({index}){source.suffix}"
            index += 1
        target = root / candidate_name
        _resolve_inside(root, candidate_name, strict=False)

        descriptor = -1
        temp: Path | None = None
        try:
            descriptor, temp_name = tempfile.mkstemp(
                prefix=".music-import-", suffix=".tmp", dir=root
            )
            temp = Path(temp_name)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, target)
            temp = None
        except OSError as exc:
            raise MusicLibraryError(f"无法保存音乐文件：{exc}") from exc
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            if temp is not None:
                try:
                    temp.unlink()
                except FileNotFoundError:
                    pass
        return {"name": candidate_name, "size": len(payload)}
