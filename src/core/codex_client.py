# -*- coding: utf-8 -*-
"""
Codex 客户端
通过 Codex CLI 调用本地登录态，复用现有 ThesisGenerator 业务逻辑。
"""

import os
import json
import re
import shutil
import subprocess
import tempfile
import stat
import sqlite3
import time
from pathlib import Path
from typing import Any, Generator, List, Optional

from .legacy_text_generator import ThesisGenerator, _validate_model_name
from .content_filter import ContentFilter


def _decode_cli_output(raw: bytes) -> str:
    """按多种编码尝试解码 CLI 输出。"""
    if not raw:
        return ""

    for encoding in ("utf-8", "utf-8-sig", "gbk", "cp936", "latin-1"):
        refs: List[str] = []
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue

    return raw.decode("utf-8", errors="replace")


def _extract_codex_error(stdout: str, stderr: str, returncode: int) -> str:
    """Extract the most useful Codex CLI error for the caller."""
    combined = "\n".join(part for part in [stderr.strip(), stdout.strip()] if part).strip()
    if not combined:
        return f"返回码 {returncode}"

    if "账户余额不足" in combined:
        return "Codex provider 返回账户余额不足，请在 cc-switch 当前配置对应的平台充值或切换到其他可用线路。"

    if "apikey格式错误" in combined:
        return "Codex provider 拒绝了当前 API key，cc-switch 当前线路的密钥格式或值无效，请检查该 provider 的 key。"

    if "Incorrect API key provided" in combined or "auth error code: invalid_api_key" in combined:
        return "Codex 认证失败：当前 API Key 无效，请重新执行 `codex login` 或更新 `OPENAI_API_KEY`。"

    if "Missing bearer or basic authentication in header" in combined:
        return "Codex 认证失败：当前会话没有可用凭证，请执行 `codex login` 或配置 `OPENAI_API_KEY`。"

    if "503 Service Unavailable" in combined and "vpsairobot.com" in combined:
        return "Codex 当前使用的第三方 provider 返回 503，请切换 provider 或稍后重试。"

    if "We're currently experiencing high demand" in combined:
        return "OpenAI Responses 服务当前负载较高，请稍后重试。"

    if "api.openai.com/v1/responses" in combined or "stream disconnected before completion" in combined:
        return "Codex 网络请求失败，请检查当前网络连接或代理配置。"

    if "Not inside a trusted directory" in combined:
        return "Codex 当前目录未被信任，需要允许该目录运行或跳过仓库检查。"

    if "failed to install system skills" in combined:
        return "Codex 技能目录初始化失败，请检查 `CODEX_HOME` 是否可写。"

    lines = [line.strip() for line in combined.splitlines() if line.strip()]
    meaningful_lines = []
    for line in lines:
        if line.startswith("OpenAI Codex v"):
            continue
        if line.startswith("WARNING: proceeding"):
            continue
        if line.startswith("workdir:"):
            continue
        if line.startswith("model:"):
            continue
        if line.startswith("provider:"):
            continue
        if line.startswith("approval:"):
            continue
        if line.startswith("sandbox:"):
            continue
        if line.startswith("reasoning effort:"):
            continue
        if line.startswith("reasoning summaries:"):
            continue
        if line.startswith("session id:"):
            continue
        if line == "--------":
            continue
        if line in {"user", "mcp startup: no servers"}:
            continue
        if line.startswith("Warning: no last agent message"):
            continue
        meaningful_lines.append(line)

    if meaningful_lines:
        return meaningful_lines[-1]

    if "no last agent message" in combined:
        return "Codex 未返回有效内容，请稍后重试。"

    return f"返回码 {returncode}"


def _ensure_writable(path: Path) -> None:
    """??????????????? Windows ?????"""
    if not path.exists():
        return

    try:
        path.chmod(path.stat().st_mode | stat.S_IWRITE)
    except OSError:
        return


def _ensure_tree_writable(root: Path) -> None:
    """???????????????? Codex ?????????"""
    if not root.exists():
        return

    _ensure_writable(root)
    for child in root.rglob("*"):
        _ensure_writable(child)


CC_SWITCH_ROOT = Path.home() / ".cc-switch"
CC_SWITCH_SETTINGS_PATH = CC_SWITCH_ROOT / "settings.json"
CC_SWITCH_DB_PATH = CC_SWITCH_ROOT / "cc-switch.db"


def _extract_toml_string_value(source: str, key: str) -> str:
    match = re.search(rf'(?m)^\s*{re.escape(key)}\s*=\s*"([^"]*)"', source or "")
    return match.group(1).strip() if match else ""


def _extract_toml_bool_value(source: str, key: str):
    match = re.search(rf'(?m)^\s*{re.escape(key)}\s*=\s*(true|false)', source or "", re.IGNORECASE)
    if not match:
        return None
    return match.group(1).lower() == "true"


def _extract_provider_block(source: str, provider_name: str) -> str:
    if not source or not provider_name:
        return ""
    pattern = rf'(?ms)^\[model_providers\.{re.escape(provider_name)}\]\s*(.*?)(?=^\[|\Z)'
    match = re.search(pattern, source)
    return match.group(1) if match else ""


def _normalize_switch_config_text(raw_text: str) -> str:
    if not raw_text:
        return ""
    return raw_text.replace("\r\n", "\n").lstrip("\ufeff").replace("??odel_provider", "model_provider", 1)


def _load_cc_switch_current_provider_id() -> str:
    if not CC_SWITCH_SETTINGS_PATH.exists():
        return ""

    try:
        settings = json.loads(CC_SWITCH_SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""

    provider_id = settings.get("currentProviderCodex")
    return provider_id.strip() if isinstance(provider_id, str) else ""


def _load_cc_switch_provider_row(provider_id: str):
    if not provider_id or not CC_SWITCH_DB_PATH.exists():
        return None

    try:
        conn = sqlite3.connect(str(CC_SWITCH_DB_PATH))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        row = cur.execute(
            "SELECT id, app_type, name, settings_config, is_current FROM providers WHERE id = ?",
            (provider_id,),
        ).fetchone()
        conn.close()
        return dict(row) if row else None
    except sqlite3.Error:
        return None


def _load_cc_switch_codex_settings() -> dict:
    provider_id = _load_cc_switch_current_provider_id()
    provider_row = _load_cc_switch_provider_row(provider_id)
    if not provider_row:
        return {}

    try:
        settings_config = json.loads(provider_row.get("settings_config") or "{}")
    except json.JSONDecodeError:
        return {}

    raw_config = _normalize_switch_config_text(settings_config.get("config", ""))
    provider_name = _extract_toml_string_value(raw_config, "model_provider") or "openai"
    provider_block = _extract_provider_block(raw_config, provider_name)
    env_key_name = _extract_toml_string_value(provider_block, "env_key")

    auth_payload = settings_config.get("auth") if isinstance(settings_config.get("auth"), dict) else {}
    api_key = os.getenv(env_key_name, "").strip() if env_key_name else ""
    auth_api_key = auth_payload.get("OPENAI_API_KEY")
    if not api_key and isinstance(auth_api_key, str) and auth_api_key.strip():
        api_key = auth_api_key.strip()

    requires_auth = _extract_toml_bool_value(provider_block, "requires_openai_auth")

    return {
        "provider_id": provider_row.get("id") or "",
        "display_name": provider_row.get("name") or "",
        "provider_name": provider_name,
        "model": _extract_toml_string_value(raw_config, "model"),
        "model_reasoning_effort": _extract_toml_string_value(raw_config, "model_reasoning_effort"),
        "model_verbosity": _extract_toml_string_value(raw_config, "model_verbosity"),
        "base_url": _extract_toml_string_value(provider_block, "base_url"),
        "wire_api": _extract_toml_string_value(provider_block, "wire_api") or "responses",
        "requires_openai_auth": True if requires_auth is None else requires_auth,
        "env_key_name": env_key_name,
        "api_key": api_key,
        "auth_payload": auth_payload,
    }


class CodexClient:
    """Codex CLI 客户端。"""

    DEFAULT_MODEL = "gpt-5.4-high"
    DEFAULT_CODEX_HOME = Path.cwd() / ".codex_home"
    GLOBAL_CODEX_HOME = Path.home() / ".codex"
    DEFAULT_PROVIDER = "openai"

    def __init__(self, model: Optional[str] = None):
        self.use_cli = True
        self._cc_switch_settings = _load_cc_switch_codex_settings()
        switch_model = str((self._cc_switch_settings or {}).get("model") or "").strip()
        env_model = os.getenv("CODEX_MODEL", "").strip()
        self.model_override = model or env_model or switch_model or self.DEFAULT_MODEL
        self.reasoning_effort_override = os.getenv(
            "CODEX_REASONING_EFFORT",
            str((self._cc_switch_settings or {}).get("model_reasoning_effort") or "").strip(),
        ).strip()
        self.verbosity_override = os.getenv(
            "CODEX_MODEL_VERBOSITY",
            str((self._cc_switch_settings or {}).get("model_verbosity") or "").strip(),
        ).strip()

        if self._check_cli():
            print("[OK] Codex CLI 已就绪（使用登录态）")
        else:
            self.use_cli = False
            print("[ERROR] Codex CLI 不可用！")
            print("请确认已安装并登录 Codex CLI")
            print("  安装：npm install -g @openai/codex@latest")
            print("  登录：codex login")

    def _iter_cli_candidates(self) -> List[str]:
        candidates: List[str] = ["codex.cmd", "codex"]

        local_app_data = os.getenv("LOCALAPPDATA")
        if local_app_data:
            fnm_root = Path(local_app_data) / "fnm_multishells"
            if fnm_root.exists():
                existing_cmds = []
                for path in fnm_root.iterdir():
                    if not path.is_dir():
                        continue
                    cmd_path = path / "codex.cmd"
                    if cmd_path.exists():
                        existing_cmds.append(cmd_path)

                dynamic_candidates = sorted(
                    existing_cmds,
                    key=lambda item: item.stat().st_mtime,
                    reverse=True,
                )
                candidates.extend(str(path) for path in dynamic_candidates)

        return candidates

    def _check_cli(self) -> bool:
        """检查 Codex CLI 是否可用。"""
        for cmd in self._iter_cli_candidates():
            try:
                result = subprocess.run(
                    [cmd, "--version"],
                    capture_output=True,
                    timeout=10,
                )
                if result.returncode == 0:
                    self._cli_cmd = cmd
                    return True
            except (subprocess.SubprocessError, OSError, FileNotFoundError):
                continue

        return False

    def _resolve_codex_home(self) -> Path:
        """默认使用项目本地 HOME，避免继承全局坏配置。"""
        explicit_home = os.getenv("CODEX_HOME")
        if explicit_home:
            return Path(explicit_home)
        return self.DEFAULT_CODEX_HOME

    def _ensure_codex_auth(self, codex_home: Path) -> None:
        """为项目本地 HOME 准备可用认证，默认同步全局登录态。"""
        auth_path = codex_home / "auth.json"
        global_auth = self.GLOBAL_CODEX_HOME / "auth.json"
        switch_settings = self._cc_switch_settings or {}
        auth_payload = switch_settings.get("auth_payload") if isinstance(switch_settings.get("auth_payload"), dict) else {}
        switch_api_key = str(switch_settings.get("api_key") or "").strip()
        prefer_env_auth = os.getenv("CODEX_PREFER_ENV_AUTH", "1").strip() != "0"
        openai_api_key = os.getenv("OPENAI_API_KEY", "").strip()

        if auth_payload:
            desired_text = json.dumps(auth_payload, ensure_ascii=False)
            current_text = auth_path.read_text(encoding="utf-8") if auth_path.exists() else ""
            if current_text != desired_text:
                _ensure_writable(auth_path)
                auth_path.write_text(desired_text, encoding="utf-8")
            return

        if switch_api_key:
            desired_text = json.dumps({"OPENAI_API_KEY": switch_api_key}, ensure_ascii=False)
            current_text = auth_path.read_text(encoding="utf-8") if auth_path.exists() else ""
            if current_text != desired_text:
                _ensure_writable(auth_path)
                auth_path.write_text(desired_text, encoding="utf-8")
            return

        if prefer_env_auth and openai_api_key:
            desired_text = json.dumps({"OPENAI_API_KEY": openai_api_key})
            current_text = auth_path.read_text(encoding="utf-8") if auth_path.exists() else ""
            if current_text != desired_text:
                _ensure_writable(auth_path)
                auth_path.write_text(desired_text, encoding="utf-8")
            return

        if global_auth.exists():
            current_text = auth_path.read_text(encoding="utf-8") if auth_path.exists() else ""
            global_text = global_auth.read_text(encoding="utf-8")
            if current_text != global_text:
                _ensure_writable(auth_path)
                shutil.copy2(global_auth, auth_path)
            return

        if openai_api_key:
            desired_text = json.dumps({"OPENAI_API_KEY": openai_api_key})
            current_text = auth_path.read_text(encoding="utf-8") if auth_path.exists() else ""
            if current_text != desired_text:
                auth_path.write_text(desired_text, encoding="utf-8")

    def _get_provider_name(self) -> str:
        explicit_provider = os.getenv("CODEX_MODEL_PROVIDER", "").strip()
        if explicit_provider:
            return explicit_provider

        switch_provider = str((self._cc_switch_settings or {}).get("provider_name") or "").strip()
        if switch_provider:
            return switch_provider

        return self.DEFAULT_PROVIDER

    def _build_config_overrides(
        self,
        reasoning_effort_override: Optional[str] = None,
        verbosity_override: Optional[str] = None,
    ) -> List[str]:
        """Build provider overrides, preferring cc-switch when explicit env overrides are absent."""
        provider = self._get_provider_name()
        overrides = ["-c", f'model_provider="{provider}"']
        reasoning_effort = (
            self.reasoning_effort_override
            if reasoning_effort_override is None
            else str(reasoning_effort_override).strip()
        )
        verbosity = (
            self.verbosity_override
            if verbosity_override is None
            else str(verbosity_override).strip()
        )
        if reasoning_effort:
            overrides.extend(["-c", f'model_reasoning_effort="{reasoning_effort}"'])
        if verbosity:
            overrides.extend(["-c", f'model_verbosity="{verbosity}"'])

        explicit_base_url = os.getenv("CODEX_BASE_URL", "").strip()
        explicit_wire_api = os.getenv("CODEX_WIRE_API", "").strip()
        explicit_requires_auth = os.getenv("CODEX_REQUIRES_OPENAI_AUTH", "").strip().lower()
        switch_settings = self._cc_switch_settings or {}

        base_url = explicit_base_url or str(switch_settings.get("base_url") or "").strip()
        wire_api = explicit_wire_api or str(switch_settings.get("wire_api") or "responses").strip() or "responses"
        requires_openai_auth = switch_settings.get("requires_openai_auth")
        env_key_name = str(switch_settings.get("env_key_name") or "").strip()
        if explicit_requires_auth:
            requires_openai_auth = explicit_requires_auth != "false"
        elif requires_openai_auth is None:
            requires_openai_auth = True

        if base_url:
            overrides.extend([
                "-c", f'model_providers.{provider}.name="{provider}"',
                "-c", f'model_providers.{provider}.base_url="{base_url}"',
                "-c", f'model_providers.{provider}.wire_api="{wire_api}"',
                "-c", f'model_providers.{provider}.requires_openai_auth={"true" if requires_openai_auth else "false"}',
            ])
            if env_key_name:
                overrides.extend([
                    "-c", f'model_providers.{provider}.env_key="{env_key_name}"',
                ])

        return overrides

    def _get_cli_env(self) -> dict:
        codex_home = self._resolve_codex_home()
        codex_home.mkdir(parents=True, exist_ok=True)
        _ensure_tree_writable(codex_home)
        self._ensure_codex_auth(codex_home)

        env = dict(os.environ)

        # 避免内层 `codex exec` 继承当前会话的禁网/线程状态。
        transient_keys = {
            "CODEX_THREAD_ID",
            "CODEX_SESSION_ID",
            "CODEX_EXECUTION_ID",
            "CODEX_APPROVAL_MODE",
        }
        for key in list(env.keys()):
            if key.startswith("CODEX_SANDBOX_") or key in transient_keys:
                env.pop(key, None)

        env.update({
            "PYTHONIOENCODING": "utf-8",
            "CODEX_HOME": str(codex_home),
        })

        switch_settings = self._cc_switch_settings or {}
        auth_payload = switch_settings.get("auth_payload") if isinstance(switch_settings.get("auth_payload"), dict) else {}
        for key, value in auth_payload.items():
            if isinstance(key, str) and isinstance(value, str) and value.strip():
                env[key] = value.strip()

        env_key_name = str(switch_settings.get("env_key_name") or "").strip()
        api_key = str(switch_settings.get("api_key") or "").strip()
        if env_key_name and api_key:
            env[env_key_name] = api_key

        if api_key:
            env["OPENAI_API_KEY"] = api_key

        return env

    def _resolve_timeout_seconds(self, prompt: str, system_prompt: Optional[str] = None) -> int:
        """按任务类型设置更合理的超时时间，避免短任务长时间无响应。"""
        text = f"{system_prompt or ''}\n{prompt or ''}"
        lowered = text.lower()

        if (
            "本科毕业论文选题" in text
            or "直接输出5个选题" in text
            or ("推荐选题" in text and "直接输出" in text)
        ):
            return 120

        if "生成5章制本科论文大纲" in text or "直接输出大纲" in text:
            return 420

        if "请撰写论文《" in text and "章节《" in text:
            return 900

        if "请根据以下论文内容生成中文摘要" in text:
            return 300

        if "参考文献" in text or "文献检索" in text or "真实文献" in text:
            return 300

        if (
            "gb/t 7714" in lowered
            or "real chinese academic references" in lowered
            or "literature search assistant" in lowered
            or "search first and then output real chinese academic references only" in lowered
            or "references, one per line" in lowered
        ):
            return 600

        if any(
            keyword in text
            for keyword in (
                "开题报告",
                "文献综述",
                "论文大纲",
                "研究内容",
                "研究方法",
                "研究思路",
                "选题背景",
                "研究目的",
                "理论意义",
                "实践意义",
            )
        ):
            return 420

        if len(text) <= 4000:
            return 180

        return 600

    def _is_search_request(self, prompt: str, system_prompt: Optional[str] = None) -> bool:
        text = f"{system_prompt or ''}\n{prompt or ''}"
        lowered = text.lower()
        return (
            "文献检索" in text
            or "真实文献" in text
            or "联网检索" in text
            or "gb/t 7714" in lowered
            or "literature search assistant" in lowered
            or "search first and then output real chinese academic references only" in lowered
            or "references, one per line" in lowered
        )

    def _resolve_request_profile(self, prompt: str, system_prompt: Optional[str] = None) -> dict:
        """根据任务类型选择更稳的推理强度、输出冗长度与心跳提示。"""
        text = f"{system_prompt or ''}\n{prompt or ''}"
        timeout_seconds = self._resolve_timeout_seconds(prompt, system_prompt)

        if self._is_search_request(prompt, system_prompt):
            return {
                "timeout_seconds": timeout_seconds,
                "reasoning_effort": "medium",
                "verbosity": "low",
                "heartbeat_label": "联网检索",
            }

        if any(
            keyword in text
            for keyword in (
                "开题报告",
                "文献综述",
                "论文大纲",
                "章节《",
                "研究内容",
                "研究方法",
                "研究思路",
                "选题背景",
                "研究目的",
                "理论意义",
                "实践意义",
            )
        ):
            return {
                "timeout_seconds": timeout_seconds,
                "reasoning_effort": "medium",
                "verbosity": "medium",
                "heartbeat_label": "生成内容",
            }

        return {
            "timeout_seconds": timeout_seconds,
            "reasoning_effort": self.reasoning_effort_override,
            "verbosity": self.verbosity_override,
            "heartbeat_label": "处理请求",
        }

    def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
        filter_content: bool = True,
        timeout_seconds: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
        verbosity: Optional[str] = None,
    ) -> str:
        """通过 Codex CLI 生成文本内容。"""
        if not self.use_cli:
            raise Exception(
                "Codex CLI 不可用！请确认已安装并登录 Codex。\n"
                "安装命令：npm install -g @openai/codex@latest\n"
                "登录命令：codex login"
            )

        result = self._generate_cli(
            prompt,
            system_prompt,
            timeout_seconds=timeout_seconds,
            reasoning_effort=reasoning_effort,
            verbosity=verbosity,
        )
        if filter_content:
            result = ContentFilter.filter_content(result)
            result = ContentFilter.fix_title_numbering(result)
        return result

    def _generate_cli(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        timeout_seconds: Optional[int] = None,
        reasoning_effort: Optional[str] = None,
        verbosity: Optional[str] = None,
    ) -> str:
        """通过 Codex CLI 非交互执行生成内容。"""
        academic_prefix = """【重要：学术写作模式】你现在是一位专业的学术论文写作助手。请使用正式、严谨的学术语言撰写内容。
- 禁止使用任何口语化、卖萌、emoji 表情或非正式表达
- 禁止使用“主人”“喵”“柴柴”等非学术用语
- 直接输出学术内容，不要有任何开场白或自我介绍
- 使用第三人称或无主语句式，避免“我”“我们”等表达
"""

        academic_prefix = """【写作要求】
请使用正式、严谨、可直接执行的中文输出。
- 不要输出寒暄、自我介绍或无关说明
- 不要编造事实、来源、数据或参考文献
- 如果任务要求先检索再回答，必须先检索并基于结果输出
"""

        if system_prompt:
            full_prompt = f"""【系统指令】{academic_prefix}{system_prompt}

【用户请求】{prompt}"""
        else:
            full_prompt = f"""{academic_prefix}
{prompt}"""

        if system_prompt:
            full_prompt = f"""【系统指令】
{academic_prefix}{system_prompt}

【用户请求】
{prompt}"""
        else:
            full_prompt = f"""{academic_prefix}
{prompt}"""

        academic_prefix = (
            "Execution rules:\n"
            "- Use formal and concise output.\n"
            "- Do not fabricate facts, sources, data, or references.\n"
            "- If the task requires search first, search first and answer from results.\n"
        )

        full_prompt = ""
        if system_prompt:
            full_prompt = (
                "System instructions:\n"
                f"{academic_prefix}{system_prompt}\n\n"
                "User request:\n"
                f"{prompt}"
            )
        else:
            full_prompt = f"{academic_prefix}\n{prompt}"

        request_profile = self._resolve_request_profile(prompt, system_prompt)
        effective_timeout = timeout_seconds or int(request_profile["timeout_seconds"])
        effective_reasoning = (
            request_profile["reasoning_effort"]
            if reasoning_effort is None
            else str(reasoning_effort).strip()
        )
        effective_verbosity = (
            request_profile["verbosity"]
            if verbosity is None
            else str(verbosity).strip()
        )
        heartbeat_label = str(request_profile["heartbeat_label"])

        model = self.model_override or self.DEFAULT_MODEL
        if model and not _validate_model_name(model):
            raise Exception(f"无效的模型名称: {model}")

        prompt_file = None
        output_file = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".txt", delete=False, encoding="utf-8"
            ) as fp:
                fp.write(full_prompt)
                prompt_file = fp.name

            with tempfile.NamedTemporaryFile(
                mode="w", suffix=".txt", delete=False, encoding="utf-8"
            ) as fp:
                output_file = fp.name

            cmd = [
                getattr(self, "_cli_cmd", "codex.cmd"),
                "exec",
                *self._build_config_overrides(
                    reasoning_effort_override=effective_reasoning,
                    verbosity_override=effective_verbosity,
                ),
                "--model",
                model,
                "--cd",
                str(Path.cwd()),
                "--sandbox",
                "read-only",
                "--skip-git-repo-check",
                "--color",
                "never",
                "--output-last-message",
                output_file,
                "-",
            ]

            with open(prompt_file, "rb") as stdin_handle:
                process = subprocess.Popen(
                    cmd,
                    stdin=stdin_handle,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=self._get_cli_env(),
                )
                start_time = time.monotonic()
                last_heartbeat = start_time

                while True:
                    if process.poll() is not None:
                        break

                    now = time.monotonic()
                    elapsed = now - start_time
                    if elapsed >= effective_timeout:
                        process.kill()
                        stdout_bytes, stderr_bytes = process.communicate()
                        raise subprocess.TimeoutExpired(
                            cmd=cmd,
                            timeout=effective_timeout,
                            output=stdout_bytes,
                            stderr=stderr_bytes,
                        )

                    if now - last_heartbeat >= 15:
                        print(f"[等待] Codex 正在{heartbeat_label}，已等待 {int(elapsed)} 秒...")
                        last_heartbeat = now

                    time.sleep(1)

                stdout_bytes, stderr_bytes = process.communicate()

            stdout = _decode_cli_output(stdout_bytes)
            stderr = _decode_cli_output(stderr_bytes)

            if process.returncode != 0:
                error_msg = _extract_codex_error(stdout, stderr, process.returncode)
                raise Exception(f"Codex CLI 错误: {error_msg}")

            if output_file and Path(output_file).exists():
                output_text = Path(output_file).read_text(encoding="utf-8", errors="replace").strip()
                if output_text:
                    return output_text

            if stdout.strip():
                return stdout.strip()

            raise Exception("Codex CLI 返回为空")
        except subprocess.TimeoutExpired as exc:
            raise Exception(
                f"Codex CLI 超时（{exc.timeout}秒），当前请求未完成"
            ) from exc
        finally:
            for path in (prompt_file, output_file):
                if path and Path(path).exists():
                    try:
                        Path(path).unlink()
                    except OSError:
                        pass

    def generate_stream(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        max_tokens: Optional[int] = None,
    ) -> Generator[str, None, None]:
        yield self.generate(prompt, system_prompt, max_tokens=max_tokens)


class CodexThesisGenerator(ThesisGenerator):
    """复用 ThesisGenerator，只对文献搜索策略做 Codex 适配。"""

    def __init__(self, client: Optional[CodexClient] = None):
        super().__init__(client or CodexClient())

    def search_references(
        self,
        topic: str,
        major: str,
        count: int = 10,
        existing_titles: List[str] = None,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        refs: List[str] = []
        existing_titles = list(existing_titles or [])
        batch_size = 1 if count >= 3 else max(1, count)

        while len(refs) < count:
            remaining = count - len(refs)
            current_batch = min(batch_size, remaining)
            codex_refs = self._search_via_codex_cli(
                topic,
                major,
                current_batch,
                existing_titles=existing_titles,
                query_plan=query_plan,
            )
            if not codex_refs:
                break

            refs.extend(codex_refs[:current_batch])
            existing_titles.extend(
                title
                for title in (
                    self._extract_reference_title(item)
                    for item in codex_refs[:current_batch]
                )
                if title
            )

        if len(refs) < count:
            print(f"[Tier3] 已禁用 AI 补齐参考文献，仅返回已核实的真实文献 {len(refs)} 篇")
        return refs[:count]

    def _search_via_codex_cli(
        self,
        topic: str,
        major: str,
        count: int,
        existing_titles: Optional[List[str]] = None,
        query_plan: Optional[Any] = None,
    ) -> List[str]:
        """调用 Codex CLI 执行真实中文文献检索。"""
        print("[搜索] Tier2: Codex 真实文献搜索...")

        if count <= 0:
            return []

        planned_queries: List[str] = []
        planned_keywords: List[str] = []
        if query_plan is not None and hasattr(query_plan, "flat_queries"):
            planned_queries = [query for query in query_plan.flat_queries()[:8] if query]
            planned_keywords = [
                keyword
                for keyword in list(getattr(query_plan, "core_keywords", [])[:8])
                if keyword
            ]

        if not planned_queries:
            planned_queries = [topic]

        existing_hint = ""
        if existing_titles:
            titles_str = "\n".join(
                f"- {title[:40]}" for title in existing_titles[:12] if title
            )
            if titles_str:
                existing_hint = f"\nExisting titles to avoid:\n{titles_str}\n"

        query_lines = "\n".join(
            f"{idx}. {query}" for idx, query in enumerate(planned_queries, 1)
        )
        keyword_text = ", ".join(planned_keywords) if planned_keywords else "not provided"
        source_hint = (
            "CNKI, Wanfang, CQVIP, Baidu Scholar, "
            "National Social Sciences Database, PubScholar"
        )
        from datetime import datetime
        current_year = datetime.now().year
        recent_start_year = current_year - 5 + 1
        prompt = f"""You must search first and then output real Chinese academic references only.
Topic: {topic}
Major: {major or "not provided"}
Core keywords: {keyword_text}
Preferred search queries:
{query_lines}
{existing_hint}
Requirements:
1. Search the web first before answering.
2. Prioritize references that can be verified from {source_hint}.
3. Keep only highly relevant domestic Chinese journal articles [J], theses [D], conference papers [C], standards [S], or official policy documents [Z].
4. Every reference must be published in the latest five calendar years ({recent_start_year}-{current_year}); reject older works even when foundational.
5. Do not use foreign-language authors, foreign journals, translated titles, or English sources.
6. Do not fabricate authors, titles, journals, schools, years, pages, standard numbers, or URLs.
7. If a reference cannot be confidently verified from the named source, do not include it.
8. Deduplicate results and avoid any title already listed above.
Output:
Return exactly {count} references, one per line, in GB/T 7714-2015 format, each starting with [number].
Do not include explanations, headings, notes, or code fences."""
        search_system_prompt = (
            "You are a literature search assistant. "
            "Search first, verify the references, and then return only the final GB/T 7714 references."
        )

        try:
            raw = self.client.generate(
                prompt,
                system_prompt=search_system_prompt,
                filter_content=False,
            )
        except Exception as exc:
            print(f"  [Tier2] Codex 检索失败: {exc}")
            if count > 1 and ("超时" in str(exc) or "timeout" in str(exc).lower()):
                smaller_count = max(1, count // 2)
                print(f"  [Tier2] 单次检索过慢，自动降级为 {smaller_count} 篇继续尝试...")
                return self._search_via_codex_cli(
                    topic,
                    major,
                    smaller_count,
                    existing_titles=existing_titles,
                    query_plan=query_plan,
                )
            return []

        references = self._parse_reference_lines(
            raw,
            count=count,
            existing_titles=existing_titles,
        )
        print(f"  [Tier2] Codex 解析出 {len(references)} 篇有效文献")
        return references[:count]

    def _parse_reference_lines(
        self,
        raw: str,
        count: int,
        existing_titles: Optional[List[str]] = None,
    ) -> List[str]:
        """从 Codex 输出中提取合格的参考文献行。"""
        existing_title_keys = {
            self._normalize_reference_title(title)
            for title in (existing_titles or [])
            if self._normalize_reference_title(title)
        }
        references: List[str] = []
        seen_titles = set(existing_title_keys)

        for line in (raw or "").splitlines():
            cleaned = line.strip().strip("`")
            cleaned = re.sub(r"^[-*\u2022]\s*", "", cleaned)
            if not cleaned or len(cleaned) < 20:
                continue

            if not cleaned.startswith("["):
                match = re.match(r"^(\d+)[.\]\s、]+(.+)$", cleaned)
                if match:
                    cleaned = f"[{match.group(1)}] {match.group(2).strip()}"

            if not self._is_valid_reference(cleaned):
                continue

            title_key = self._normalize_reference_title(
                self._extract_reference_title(cleaned)
            )
            if title_key and title_key in seen_titles:
                continue
            if title_key:
                seen_titles.add(title_key)

            references.append(cleaned)
            if len(references) >= count:
                break

        return references

    def _extract_reference_title(self, line: str) -> str:
        """从 GB/T 7714 行中尽量提取标题，便于去重。"""
        text = re.sub(r"^\[\d+\]\s*", "", line).strip()
        match = re.search(r"[\.。]\s*(.+?)\[[JDMCN]\]", text)
        if match:
            return match.group(1).strip()
        match = re.search(r"(.+?)\[[JDMCN]\]", text)
        if match:
            return match.group(1).strip()
        return ""

    def _normalize_reference_title(self, title: str) -> str:
        text = re.sub(r"\s+", "", str(title or ""))
        text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
        return text.lower()
