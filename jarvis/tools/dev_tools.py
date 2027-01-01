"""Developer & safe terminal tools (VS Code, git status, project listing, guarded commands)."""

from __future__ import annotations

import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

from jarvis.config import BASE_DIR
from jarvis.tools.registry import ToolDefinition, ToolRegistry

READ_ONLY_COMMANDS = {
    "ls",
    "dir",
    "pwd",
    "whoami",
    "date",
    "uname",
    "hostname",
    "echo",
    "df",
    "free",
    "uptime",
    "python",
    "python3",
    "node",
    "npm",
    "git",
}

BLOCKED_TOKENS = {
    "rm",
    "sudo",
    "shutdown",
    "reboot",
    "mkfs",
    "dd",
    "chmod",
    "chown",
    "killall",
    "format",
    "del",
    "rmdir",
}

FORBIDDEN_CHARS = {";", "&&", "||", "|", "`", "$(", ">", "<"}


def _open_vscode(path: str = "") -> dict[str, Any]:
    target = Path(path).expanduser().resolve() if path.strip() else BASE_DIR
    code_bin = shutil.which("code")
    if not code_bin:
        return {"ok": False, "summary": "VS Code CLI ('code') was not found on PATH."}
    try:
        subprocess.Popen(
            [code_bin, str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {
            "ok": True,
            "summary": f"Opened VS Code at {target.name}.",
            "data": {"path": str(target)},
        }
    except OSError as exc:
        return {"ok": False, "summary": f"Failed to open VS Code: {exc}"}


def _git_status(repo_path: str = "") -> dict[str, Any]:
    target = Path(repo_path).expanduser().resolve() if repo_path.strip() else BASE_DIR
    if not target.exists():
        return {"ok": False, "summary": f"Path '{target}' does not exist."}
    try:
        status_proc = subprocess.run(
            ["git", "-C", str(target), "status", "--short", "--branch"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if status_proc.returncode != 0:
            return {"ok": False, "summary": f"'{target.name}' is not a git repository or git failed."}
        log_proc = subprocess.run(
            ["git", "-C", str(target), "log", "-n", "3", "--oneline"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        status_text = status_proc.stdout.strip()
        lines = status_text.splitlines()
        branch_line = lines[0] if lines else "unknown branch"
        changed = max(0, len(lines) - 1)
        summary = (
            f"In {target.name}, {branch_line.replace('## ', 'on branch ')}. "
            + ("Working tree is clean." if changed == 0 else f"There are {changed} changed file{'s' if changed != 1 else ''}.")
        )
        return {
            "ok": True,
            "summary": summary,
            "data": {
                "repo": str(target),
                "status": status_text,
                "recent_commits": log_proc.stdout.strip().splitlines(),
            },
        }
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "summary": f"Could not check git status: {exc}"}


def _list_projects(directory: str = "") -> dict[str, Any]:
    root = Path(directory).expanduser().resolve() if directory.strip() else Path.home()
    if not root.exists() or not root.is_dir():
        return {"ok": False, "summary": f"Directory '{root}' does not exist."}
    repos: list[str] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        if (child / ".git").exists():
            repos.append(child.name)
        else:
            for grand in child.iterdir():
                if grand.is_dir() and (grand / ".git").exists():
                    repos.append(f"{child.name}/{grand.name}")
                    if len(repos) >= 15:
                        break
        if len(repos) >= 15:
            break

    if not repos:
        return {"ok": True, "summary": f"No git projects found directly under {root.name}.", "data": {"projects": []}}
    return {
        "ok": True,
        "summary": f"Found {len(repos)} project{'s' if len(repos) != 1 else ''}: {', '.join(repos[:5])}.",
        "data": {"projects": repos, "root": str(root)},
    }


def _run_safe_command(command: str) -> dict[str, Any]:
    raw = command.strip()
    if not raw:
        return {"ok": False, "summary": "Please provide a command to run."}

    for token in FORBIDDEN_CHARS:
        if token in raw:
            return {
                "ok": False,
                "summary": "For safety, shell chaining, pipes, and redirection are blocked in voice commands.",
            }

    try:
        parts = shlex.split(raw)
    except ValueError as exc:
        return {"ok": False, "summary": f"Could not parse command: {exc}"}

    if not parts:
        return {"ok": False, "summary": "Empty command."}

    exe = Path(parts[0]).name.lower()
    if exe in BLOCKED_TOKENS:
        return {
            "ok": False,
            "summary": f"Command '{exe}' is blocked for safety.",
        }

    if exe not in READ_ONLY_COMMANDS:
        return {
            "ok": False,
            "summary": f"Command '{exe}' is not in the safe read-only allowlist ({', '.join(sorted(READ_ONLY_COMMANDS))}).",
        }

    # Extra guard for git: only allow read-only subcommands
    if exe == "git" and len(parts) > 1 and parts[1] not in {"status", "log", "branch", "diff", "remote", "version"}:
        return {
            "ok": False,
            "summary": f"Only read-only git commands are allowed via voice (status, log, branch, diff, remote).",
        }

    try:
        proc = subprocess.run(
            parts,
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        preview = out[:600] + ("..." if len(out) > 600 else "")
        return {
            "ok": proc.returncode == 0,
            "summary": preview or f"Finished '{raw}' with exit code {proc.returncode}.",
            "data": {"command": raw, "exit_code": proc.returncode, "output": out[:2000]},
        }
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "summary": f"Failed to run '{raw}': {exc}"}


def register_dev_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="open_vscode",
            description="Open Visual Studio Code at the Jarvis workspace or a specified directory.",
            category="dev",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Optional path to open in VS Code."}
                },
            },
            handler=_open_vscode,
        )
    )

    registry.register(
        ToolDefinition(
            name="git_status",
            description="Check git branch, changed files, and recent commits for a repository.",
            category="dev",
            parameters={
                "type": "object",
                "properties": {
                    "repo_path": {"type": "string", "description": "Optional repository path (defaults to Jarvis)."}
                },
            },
            handler=_git_status,
        )
    )

    registry.register(
        ToolDefinition(
            name="list_projects",
            description="List local git projects under your home directory or a specified path.",
            category="dev",
            parameters={
                "type": "object",
                "properties": {
                    "directory": {"type": "string", "description": "Optional parent directory."}
                },
            },
            handler=_list_projects,
        )
    )

    registry.register(
        ToolDefinition(
            name="run_safe_command",
            description="Run a safe, read-only terminal command (ls, pwd, date, uname, git status/log/branch/diff, python3 --version, etc.).",
            category="dev",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Read-only command to execute."}
                },
                "required": ["command"],
            },
            handler=_run_safe_command,
        )
    )
