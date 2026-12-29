"""一键启动配电网本体推理 FastAPI 服务。"""

from __future__ import annotations

import argparse

import uvicorn

from backend.env import load_env_file


def main() -> None:
    load_env_file()
    parser = argparse.ArgumentParser(description="启动配电网本体模型与知识推理 FastAPI 服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8000, help="监听端口（默认 8000）")
    parser.add_argument("--reload", action="store_true", help="开发热重载模式")
    args = parser.parse_args()

    uvicorn.run(
        "backend.api.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
