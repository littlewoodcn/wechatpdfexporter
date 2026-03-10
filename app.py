#!/usr/bin/env python3

from __future__ import annotations

import sys


def show_error_dialog(title: str, message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(title, message)
        root.destroy()
    except Exception:
        print(f"{title}: {message}", file=sys.stderr)


def main() -> int:
    try:
        from wechat_pdf.gui import launch_app
    except ImportError as exc:
        show_error_dialog(
            "启动失败",
            (
                "应用依赖没有安装完整，无法启动。\n\n"
                f"缺失模块：{exc}\n"
                "请重新运行 build_mac_app.sh 重新打包。"
            ),
        )
        return 1

    try:
        return launch_app()
    except Exception as exc:
        show_error_dialog("运行失败", str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

