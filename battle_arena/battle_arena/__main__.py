# -*- coding:utf-8 -*-
"""CLI 入口：``python -m battle_arena run <config.json>``。"""

from __future__ import annotations

import argparse
import sys

from .config import ConfigError
from .custom_skills import CustomSkillError
from .runner import simulate, simulate_batch


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="battle_arena",
        description="三国志战略版通用对战模拟器",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="运行一场或多场对战")
    run_parser.add_argument("config", help="对战配置 JSON 文件路径")
    run_parser.add_argument(
        "--seed", type=int, default=None, help="随机种子（保证结果可复现）"
    )
    run_parser.add_argument(
        "--repeat",
        type=int,
        default=1,
        help="模拟场数；大于 1 时输出蒙特卡洛胜率统计",
    )
    run_parser.add_argument(
        "--no-report",
        action="store_true",
        help="不输出逐行战报，只输出统计摘要",
    )

    web_parser = subparsers.add_parser("web", help="启动网页端布阵与对战界面")
    web_parser.add_argument(
        "--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1"
    )
    web_parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="监听端口；缺省按项目实例端口段自动选择（主 8300~8500 / 克隆 8700~9000）",
    )
    web_parser.add_argument(
        "--open", action="store_true", dest="open_browser", help="启动后自动打开浏览器"
    )
    web_parser.add_argument(
        "--reload",
        action="store_true",
        help="守护模式：后端代码文件更新时自动重启网页服务（2026-11-26）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "web":
        if args.reload:
            from .reload_server import run_with_reload

            return run_with_reload(
                host=args.host,
                port=args.port,
                open_browser=args.open_browser,
            )

        from .web_server import serve

        return serve(
            host=args.host,
            port=args.port,
            open_browser=args.open_browser,
        )

    try:
        if args.repeat <= 1:
            outcome = simulate(args.config, seed=args.seed)
            if not args.no_report:
                print(outcome.report_text)
            print(outcome.summary_text)
        else:
            batch = simulate_batch(
                args.config, repeat=args.repeat, seed=args.seed
            )
            print(batch.to_text())
    except (ConfigError, CustomSkillError, KeyError, ValueError, RuntimeError) as exc:
        message = exc.args[0] if exc.args else str(exc)
        print(f"错误：{message}", file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
