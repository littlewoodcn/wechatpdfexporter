from __future__ import annotations

import queue
import re
import threading
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from .clean_exporter import export_wechat_article
from .safari_exporter import export_page_to_pdf


DEFAULT_OUTPUT_DIR = Path.home() / "Downloads" / "WeChatPDFs"
URL_PATTERN = re.compile(r"https?://\S+")


class WeChatPdfApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("微信公众号 PDF 导出器")
        self.root.geometry("840x620")
        self.root.minsize(760, 560)

        self.output_dir_var = tk.StringVar(value=str(DEFAULT_OUTPUT_DIR))
        self.mode_var = tk.StringVar(value="clean")
        self.progress_var = tk.DoubleVar(value=0)
        self.status_var = tk.StringVar(value="准备就绪")
        self.start_button: ttk.Button | None = None
        self.log_widget: scrolledtext.ScrolledText | None = None
        self.message_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self.worker: threading.Thread | None = None

        self._build_ui()
        self.root.after(150, self._poll_queue)

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        header = ttk.Frame(self.root, padding=(18, 18, 18, 8))
        header.grid(row=0, column=0, sticky="nsew")
        header.columnconfigure(0, weight=1)

        title = ttk.Label(
            header,
            text="批量保存微信公众号文章为 PDF",
            font=("PingFang SC", 22, "bold"),
        )
        title.grid(row=0, column=0, sticky="w")
        subtitle = ttk.Label(
            header,
            text="把一个或多个公众号文章链接粘贴进来，选择保存目录后开始导出。",
            foreground="#555555",
        )
        subtitle.grid(row=1, column=0, sticky="w", pady=(6, 0))

        controls = ttk.Frame(self.root, padding=(18, 4, 18, 8))
        controls.grid(row=1, column=0, sticky="nsew")
        controls.columnconfigure(0, weight=1)

        urls_label = ttk.Label(controls, text="公众号链接（支持多条，每行一条或直接整段粘贴）")
        urls_label.grid(row=0, column=0, columnspan=3, sticky="w")

        self.urls_input = scrolledtext.ScrolledText(
            controls,
            height=9,
            wrap=tk.WORD,
            font=("SF Mono", 12),
            relief=tk.SOLID,
            borderwidth=1,
        )
        self.urls_input.grid(row=1, column=0, columnspan=3, sticky="nsew", pady=(6, 14))
        controls.rowconfigure(1, weight=1)

        output_label = ttk.Label(controls, text="保存文件夹")
        output_label.grid(row=2, column=0, sticky="w")

        output_entry = ttk.Entry(controls, textvariable=self.output_dir_var)
        output_entry.grid(row=3, column=0, sticky="ew", pady=(6, 12))

        browse_button = ttk.Button(controls, text="选择文件夹", command=self._choose_output_dir)
        browse_button.grid(row=3, column=1, sticky="w", padx=(10, 0), pady=(6, 12))

        actions = ttk.Frame(controls)
        actions.grid(row=3, column=2, sticky="e", pady=(6, 12))
        ttk.Radiobutton(actions, text="纯净排版", value="clean", variable=self.mode_var).grid(
            row=0,
            column=0,
            padx=(0, 12),
        )
        ttk.Radiobutton(actions, text="Safari 原网页", value="safari", variable=self.mode_var).grid(
            row=0,
            column=1,
        )

        tip = ttk.Label(
            controls,
            text="Safari 模式需要先在 Safari -> Develop 中开启 Allow Remote Automation。",
            foreground="#8A5A00",
        )
        tip.grid(row=4, column=0, columnspan=3, sticky="w")

        footer = ttk.Frame(self.root, padding=(18, 0, 18, 18))
        footer.grid(row=2, column=0, sticky="nsew")
        footer.columnconfigure(0, weight=1)
        footer.rowconfigure(1, weight=1)

        progress = ttk.Progressbar(
            footer,
            variable=self.progress_var,
            mode="determinate",
            maximum=100,
        )
        progress.grid(row=0, column=0, sticky="ew")

        self.log_widget = scrolledtext.ScrolledText(
            footer,
            height=12,
            wrap=tk.WORD,
            font=("SF Mono", 11),
            state=tk.DISABLED,
            relief=tk.SOLID,
            borderwidth=1,
        )
        self.log_widget.grid(row=1, column=0, sticky="nsew", pady=(12, 10))

        bottom_bar = ttk.Frame(footer)
        bottom_bar.grid(row=2, column=0, sticky="ew")
        bottom_bar.columnconfigure(0, weight=1)

        status = ttk.Label(bottom_bar, textvariable=self.status_var)
        status.grid(row=0, column=0, sticky="w")

        clear_button = ttk.Button(bottom_bar, text="清空日志", command=self._clear_log)
        clear_button.grid(row=0, column=1, padx=(0, 10))

        self.start_button = ttk.Button(bottom_bar, text="开始导出", command=self._start_export)
        self.start_button.grid(row=0, column=2)

    def _choose_output_dir(self) -> None:
        chosen = filedialog.askdirectory(
            title="选择 PDF 保存目录",
            initialdir=self.output_dir_var.get() or str(Path.home()),
            mustexist=False,
        )
        if chosen:
            self.output_dir_var.set(chosen)

    def _clear_log(self) -> None:
        if self.log_widget is None:
            return
        self.log_widget.configure(state=tk.NORMAL)
        self.log_widget.delete("1.0", tk.END)
        self.log_widget.configure(state=tk.DISABLED)

    def _append_log(self, message: str) -> None:
        if self.log_widget is None:
            return
        self.log_widget.configure(state=tk.NORMAL)
        self.log_widget.insert(tk.END, message.rstrip() + "\n")
        self.log_widget.see(tk.END)
        self.log_widget.configure(state=tk.DISABLED)

    def _parse_urls(self) -> list[str]:
        raw_text = self.urls_input.get("1.0", tk.END)
        found = []
        seen: set[str] = set()
        for match in URL_PATTERN.findall(raw_text):
            cleaned = match.strip().rstrip("，。,；;）)]")
            if cleaned not in seen:
                found.append(cleaned)
                seen.add(cleaned)
        return found

    def _start_export(self) -> None:
        urls = self._parse_urls()
        output_dir = Path(self.output_dir_var.get()).expanduser()
        if not urls:
            messagebox.showwarning("缺少链接", "请先输入至少一个微信公众号链接。")
            return
        if not self.output_dir_var.get().strip():
            messagebox.showwarning("缺少保存目录", "请先选择一个 PDF 保存目录。")
            return
        output_dir.mkdir(parents=True, exist_ok=True)

        if self.worker and self.worker.is_alive():
            messagebox.showinfo("正在处理中", "当前还有导出任务在进行。")
            return

        self.progress_var.set(0)
        self.status_var.set(f"准备导出 {len(urls)} 篇文章")
        self._append_log(f"开始导出，共 {len(urls)} 篇，输出目录：{output_dir}")
        if self.start_button is not None:
            self.start_button.configure(state=tk.DISABLED)

        self.worker = threading.Thread(
            target=self._run_exports,
            args=(urls, output_dir, self.mode_var.get()),
            daemon=True,
        )
        self.worker.start()

    def _run_exports(self, urls: list[str], output_dir: Path, mode: str) -> None:
        successes: list[str] = []
        errors: list[tuple[str, str]] = []

        for index, url in enumerate(urls, start=1):
            self.message_queue.put(("log", f"[{index}/{len(urls)}] 正在处理：{url}"))
            try:
                if mode == "safari":
                    output_path = export_page_to_pdf(url, output_dir=output_dir)
                else:
                    output_path = export_wechat_article(url, output_dir=output_dir)
                successes.append(str(output_path))
                self.message_queue.put(("log", f"完成：{output_path}"))
            except Exception as exc:
                errors.append((url, str(exc)))
                self.message_queue.put(("log", f"失败：{url}\n原因：{exc}"))
            self.message_queue.put(("progress", (index, len(urls))))

        self.message_queue.put(
            (
                "done",
                {
                    "successes": successes,
                    "errors": errors,
                    "output_dir": str(output_dir),
                },
            )
        )

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.message_queue.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "progress":
                    index, total = payload
                    self.progress_var.set((index / total) * 100)
                    self.status_var.set(f"处理中 {index}/{total}")
                elif kind == "done":
                    self._finish_export(payload)
        except queue.Empty:
            pass
        finally:
            self.root.after(150, self._poll_queue)

    def _finish_export(self, payload: dict) -> None:
        successes = payload["successes"]
        errors = payload["errors"]
        output_dir = payload["output_dir"]
        self.progress_var.set(100 if successes or errors else 0)
        self.status_var.set(f"完成，成功 {len(successes)} 篇，失败 {len(errors)} 篇")
        if self.start_button is not None:
            self.start_button.configure(state=tk.NORMAL)

        if errors:
            self._append_log("导出结束，存在失败项目。")
            messagebox.showwarning(
                "导出完成",
                f"成功 {len(successes)} 篇，失败 {len(errors)} 篇。\n输出目录：{output_dir}",
            )
        else:
            self._append_log("导出结束，全部完成。")
            messagebox.showinfo(
                "导出完成",
                f"已成功导出 {len(successes)} 篇文章。\n输出目录：{output_dir}",
            )


def launch_app() -> int:
    root = tk.Tk()
    style = ttk.Style(root)
    try:
        style.theme_use("aqua")
    except tk.TclError:
        pass
    WeChatPdfApp(root)
    root.mainloop()
    return 0

