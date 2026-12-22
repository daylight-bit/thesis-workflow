import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    import yaml
except Exception:  # pragma: no cover - 仅作兼容兜底
    yaml = None


PROJECT_ROOT = Path(__file__).resolve().parent
THESIS_ASSISTANT = PROJECT_ROOT / "thesis_assistant.py"
GUI_MEMORY_FILE = PROJECT_ROOT / "gui_launcher_memory.json"


class ThesisGuiLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("论文生成助手 - Direct Import")
        self.root.geometry("1020x760")

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.process: Optional[subprocess.Popen] = None
        self.worker_thread: Optional[threading.Thread] = None
        self.last_output_dir: Optional[Path] = None
        self.last_word_path: Optional[Path] = None
        self.last_log_path: Optional[Path] = None
        self.is_stopping = False

        self.config_path_var = tk.StringVar()
        self.proposal_path_var = tk.StringVar()
        self.thesis_path_var = tk.StringVar()
        self.refs_path_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="both")
        self.trust_user_refs_var = tk.BooleanVar(value=True)

        self._load_memory()
        self._build_ui()
        self.root.after(120, self._drain_log_queue)

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(container, text="输入材料", padding=12)
        form.pack(fill=tk.X)

        self._build_path_row(
            form,
            row=0,
            label="配置文件",
            variable=self.config_path_var,
            filetypes=[("YAML 文件", "*.yaml *.yml"), ("所有文件", "*.*")],
        )
        self._build_path_row(
            form,
            row=1,
            label="proposal_content.md",
            variable=self.proposal_path_var,
            filetypes=[("Markdown 文件", "*.md"), ("所有文件", "*.*")],
        )
        self._build_path_row(
            form,
            row=2,
            label="thesis_content.md",
            variable=self.thesis_path_var,
            filetypes=[("Markdown 文件", "*.md"), ("所有文件", "*.*")],
        )
        self._build_path_row(
            form,
            row=3,
            label="refs.txt",
            variable=self.refs_path_var,
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
        )

        option_frame = ttk.Frame(form)
        option_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        option_frame.columnconfigure(4, weight=1)

        ttk.Label(option_frame, text="模式").grid(row=0, column=0, sticky="w")
        mode_box = ttk.Combobox(
            option_frame,
            textvariable=self.mode_var,
            values=("proposal", "thesis", "both"),
            state="readonly",
            width=12,
        )
        mode_box.grid(row=0, column=1, sticky="w", padx=(8, 16))

        trust_box = ttk.Checkbutton(
            option_frame,
            text="trust-user-refs（默认勾选）",
            variable=self.trust_user_refs_var,
        )
        trust_box.grid(row=0, column=2, sticky="w")

        button_frame = ttk.Frame(container, padding=(0, 12, 0, 8))
        button_frame.pack(fill=tk.X)

        self.generate_button = ttk.Button(button_frame, text="开始生成", command=self._start_generation)
        self.generate_button.pack(side=tk.LEFT)

        self.stop_button = ttk.Button(
            button_frame,
            text="停止生成",
            command=self._stop_generation,
            state=tk.DISABLED,
        )
        self.stop_button.pack(side=tk.LEFT, padx=(8, 0))

        self.open_output_button = ttk.Button(
            button_frame,
            text="打开输出文件夹",
            command=self._open_output_dir,
            state=tk.DISABLED,
        )
        self.open_output_button.pack(side=tk.LEFT, padx=(8, 0))

        self.open_word_button = ttk.Button(
            button_frame,
            text="打开最新Word",
            command=self._open_latest_word,
            state=tk.DISABLED,
        )
        self.open_word_button.pack(side=tk.LEFT, padx=(8, 0))

        self.open_log_button = ttk.Button(
            button_frame,
            text="打开生成日志",
            command=self._open_latest_log,
            state=tk.DISABLED,
        )
        self.open_log_button.pack(side=tk.LEFT, padx=(8, 0))

        clear_button = ttk.Button(button_frame, text="清空日志", command=self._clear_log)
        clear_button.pack(side=tk.LEFT, padx=(8, 0))

        log_frame = ttk.LabelFrame(container, text="运行日志", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True)
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)

        self.log_text = tk.Text(log_frame, wrap=tk.WORD, font=("Consolas", 10))
        self.log_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.log_text.configure(yscrollcommand=scrollbar.set)
        self.log_text.insert(
            tk.END,
            "欢迎使用 direct_import 图形界面。请选择配置文件和 Markdown 材料后开始生成。\n"
            "建议优先准备：config.yaml、proposal_content.md、thesis_content.md、refs.txt。\n",
        )
        self.log_text.configure(state=tk.DISABLED)

    def _build_path_row(self, parent, row: int, label: str, variable: tk.StringVar, filetypes) -> None:
        parent.columnconfigure(1, weight=1)
        ttk.Label(parent, text=label, width=18).grid(row=row, column=0, sticky="w", pady=4)
        entry = ttk.Entry(parent, textvariable=variable)
        entry.grid(row=row, column=1, sticky="ew", padx=(8, 8), pady=4)
        button = ttk.Button(
            parent,
            text="选择文件",
            command=lambda: self._choose_file(variable, filetypes),
        )
        button.grid(row=row, column=2, sticky="e", pady=4)

    def _choose_file(self, variable: tk.StringVar, filetypes) -> None:
        selected = filedialog.askopenfilename(
            title="选择文件",
            initialdir=str(PROJECT_ROOT),
            filetypes=filetypes,
        )
        if selected:
            variable.set(selected)
            self._save_memory()

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, message)
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _drain_log_queue(self) -> None:
        try:
            while True:
                message = self.log_queue.get_nowait()
                self._append_log(message)
        except queue.Empty:
            pass
        self.root.after(120, self._drain_log_queue)

    def _clear_log(self) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _load_memory(self) -> None:
        if not GUI_MEMORY_FILE.exists():
            return
        try:
            data = json.loads(GUI_MEMORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return
        self.config_path_var.set(str(data.get("config_path", "") or ""))
        self.proposal_path_var.set(str(data.get("proposal_path", "") or ""))
        self.thesis_path_var.set(str(data.get("thesis_path", "") or ""))
        self.refs_path_var.set(str(data.get("refs_path", "") or ""))
        self.mode_var.set(str(data.get("mode", "both") or "both"))
        self.trust_user_refs_var.set(bool(data.get("trust_user_refs", True)))

    def _save_memory(self) -> None:
        payload = {
            "config_path": self.config_path_var.get().strip(),
            "proposal_path": self.proposal_path_var.get().strip(),
            "thesis_path": self.thesis_path_var.get().strip(),
            "refs_path": self.refs_path_var.get().strip(),
            "mode": self.mode_var.get().strip(),
            "trust_user_refs": bool(self.trust_user_refs_var.get()),
        }
        try:
            GUI_MEMORY_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _read_student_name(self, config_path: Path) -> str:
        if not config_path.exists():
            return ""
        if yaml is not None:
            try:
                data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
                student = data.get("student", {}) or {}
                return str(student.get("name", "") or "").strip()
            except Exception:
                return ""
        return ""

    def _build_command(self) -> list[str]:
        config_path = Path(self.config_path_var.get().strip())
        proposal_path = self.proposal_path_var.get().strip()
        thesis_path = self.thesis_path_var.get().strip()
        refs_path = self.refs_path_var.get().strip()
        mode = self.mode_var.get().strip()

        if not config_path.exists():
            raise ValueError("请先选择有效的配置文件。")
        if mode in {"proposal", "both"} and not proposal_path:
            raise ValueError("当前模式需要选择 proposal_content.md。")
        if mode in {"thesis", "both"} and not thesis_path:
            raise ValueError("当前模式需要选择 thesis_content.md。")

        command = [
            sys.executable,
            str(THESIS_ASSISTANT),
            "--config",
            str(config_path),
            "--mode",
            mode,
            "--generation-mode",
            "semi_auto",
            "--ai-engine",
            "codex",
            "--no-strict-references",
        ]

        if proposal_path:
            command.extend(["--direct-import-proposal", proposal_path])
        if thesis_path:
            command.extend(["--direct-import-thesis", thesis_path])
        if refs_path:
            command.extend(["--user-references", refs_path])
        if self.trust_user_refs_var.get():
            command.append("--trust-user-refs")

        student_name = self._read_student_name(config_path)
        self.last_output_dir = PROJECT_ROOT / "output" / student_name if student_name else None
        self.last_word_path = None
        self.last_log_path = None
        return command

    def _start_generation(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showinfo("提示", "当前已有生成任务在运行，请等待完成。")
            return

        try:
            command = self._build_command()
        except ValueError as exc:
            messagebox.showwarning("输入不完整", str(exc))
            return

        self._save_memory()
        self.is_stopping = False
        self.generate_button.configure(state=tk.DISABLED)
        self.stop_button.configure(state=tk.NORMAL)
        self.open_output_button.configure(state=tk.DISABLED)
        self.open_word_button.configure(state=tk.DISABLED)
        self.open_log_button.configure(state=tk.DISABLED)
        self.log_queue.put("\n========== 开始执行 ==========\n")
        self.log_queue.put("命令：{}\n\n".format(" ".join(f'"{item}"' if " " in item else item for item in command)))

        self.worker_thread = threading.Thread(target=self._run_command, args=(command,), daemon=True)
        self.worker_thread.start()

    def _run_command(self, command: list[str]) -> None:
        success = False
        try:
            self.process = subprocess.Popen(
                command,
                cwd=str(PROJECT_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )

            assert self.process.stdout is not None
            for line in self.process.stdout:
                self.log_queue.put(line)

            return_code = self.process.wait()
            success = (return_code == 0) and (not self.is_stopping)
            self.log_queue.put(f"\n========== 执行结束，退出码：{return_code} ==========\n")
        except Exception as exc:
            self.log_queue.put(f"\n[ERROR] 启动失败：{exc}\n")
        finally:
            self.process = None
            self.root.after(0, lambda: self._on_process_finished(success))

    def _stop_generation(self) -> None:
        if not self.process:
            return
        self.is_stopping = True
        self.log_queue.put("\n[INFO] 正在尝试停止生成任务，请稍候...\n")
        try:
            self.process.terminate()
        except Exception as exc:
            self.log_queue.put(f"[WARN] 终止进程失败：{exc}\n")
        self.stop_button.configure(state=tk.DISABLED)

    def _detect_latest_word(self) -> Optional[Path]:
        if not self.last_output_dir or not self.last_output_dir.exists():
            return None
        docx_files = sorted(
            self.last_output_dir.glob("*.docx"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        if not docx_files:
            return None

        thesis_candidates = [item for item in docx_files if "开题报告" not in item.stem]
        if thesis_candidates:
            return thesis_candidates[0]
        return docx_files[0]

    def _detect_latest_log(self) -> Optional[Path]:
        if not self.last_output_dir or not self.last_output_dir.exists():
            return None
        log_candidates = sorted(
            self.last_output_dir.glob("*.txt"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        return log_candidates[0] if log_candidates else None

    def _on_process_finished(self, success: bool) -> None:
        self.generate_button.configure(state=tk.NORMAL)
        self.stop_button.configure(state=tk.DISABLED)

        if self.last_output_dir and self.last_output_dir.exists():
            self.open_output_button.configure(state=tk.NORMAL)

        self.last_word_path = self._detect_latest_word()
        if self.last_word_path and self.last_word_path.exists():
            self.open_word_button.configure(state=tk.NORMAL)
        self.last_log_path = self._detect_latest_log()
        if self.last_log_path and self.last_log_path.exists():
            self.open_log_button.configure(state=tk.NORMAL)

        if self.is_stopping:
            self.is_stopping = False
            messagebox.showinfo("已停止", "生成任务已停止。")
            return

        if success:
            mode = self.mode_var.get().strip()
            if mode == "proposal":
                message = "开题报告已生成。"
            elif mode == "thesis":
                message = "论文正文已生成。"
            else:
                message = "开题报告和论文正文已生成。"
            if self.last_word_path and self.last_word_path.exists():
                self._open_path(self.last_word_path)
            messagebox.showinfo("生成完成", message)
        else:
            messagebox.showwarning("执行完成", "生成流程已结束，请查看日志确认具体问题。")

    def _open_path(self, target: Path) -> None:
        try:
            os.startfile(str(target))
        except AttributeError:
            subprocess.Popen(["explorer", str(target)])
        except Exception as exc:
            messagebox.showwarning("打开失败", f"无法打开：{target}\n{exc}")

    def _open_output_dir(self) -> None:
        target = self.last_output_dir
        if not target:
            messagebox.showinfo("提示", "当前尚未识别到输出目录。")
            return
        if not target.exists():
            messagebox.showwarning("提示", f"输出目录不存在：{target}")
            return
        self._open_path(target)

    def _open_latest_word(self) -> None:
        if not self.last_word_path:
            self.last_word_path = self._detect_latest_word()
        if not self.last_word_path or not self.last_word_path.exists():
            messagebox.showinfo("提示", "当前尚未识别到最新生成的 Word 文件。")
            return
        self._open_path(self.last_word_path)

    def _open_latest_log(self) -> None:
        if not self.last_log_path:
            self.last_log_path = self._detect_latest_log()
        if not self.last_log_path or not self.last_log_path.exists():
            messagebox.showinfo("提示", "当前尚未识别到最新生成的日志文件。")
            return
        self._open_path(self.last_log_path)


def main() -> None:
    root = tk.Tk()
    app = ThesisGuiLauncher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
