#!/usr/bin/env python3
"""port-sheriff —— 端口被谁占了？一键查出进程，必要时安全结束。

  python port_sheriff.py            # 列出所有监听端口
  python port_sheriff.py 8080       # 只看 8080
  python port_sheriff.py 8080 --kill

Windows 走 netstat + tasklist，Linux/macOS 走 ss / lsof。零依赖。
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import re
import shutil
import signal
import subprocess
import sys

IS_WINDOWS = os.name == "nt"


def fix_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def run(command: list[str]) -> str:
    try:
        completed = subprocess.run(command, capture_output=True, text=True, errors="replace")
    except FileNotFoundError:
        return ""
    return completed.stdout or ""


def split_hostport(address: str) -> tuple[str, int | None]:
    address = address.strip()
    if address.startswith("["):  # [::]:8080
        host, _, port = address.rpartition("]:")
        return host + "]", int(port) if port.isdigit() else None
    host, _, port = address.rpartition(":")
    return host, int(port) if port.isdigit() else None


def windows_process_names() -> dict[int, str]:
    names: dict[int, str] = {}
    for row in csv.reader(io.StringIO(run(["tasklist", "/FO", "CSV", "/NH"]))):
        if len(row) >= 2 and row[1].strip().isdigit():
            names[int(row[1])] = row[0]
    return names


def listeners_windows() -> list[dict]:
    pid_names = windows_process_names()
    rows: list[dict] = []
    for line in run(["netstat", "-ano", "-p", "tcp"]).splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
            continue
        host, port = split_hostport(parts[1])
        pid = int(parts[4]) if parts[4].isdigit() else -1
        rows.append({
            "proto": "tcp",
            "port": port,
            "host": host,
            "pid": pid,
            "process": pid_names.get(pid, "?"),
        })
    return rows


def listeners_ss() -> list[dict]:
    rows: list[dict] = []
    output = run(["ss", "-lntup"])
    for line in output.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 5:
            continue
        proto = parts[0].lower()
        host, port = split_hostport(parts[4])
        pid_match = re.search(r"pid=(\d+)", line)
        name_match = re.search(r'users:\(\("([^"]+)"', line)
        pid = int(pid_match.group(1)) if pid_match else -1
        rows.append({
            "proto": proto,
            "port": port,
            "host": host,
            "pid": pid,
            "process": name_match.group(1) if name_match else "?",
        })
    return rows


def listeners_lsof() -> list[dict]:
    rows: list[dict] = []
    output = run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpcn"])
    current: dict = {}
    for line in output.splitlines():
        if line.startswith("p"):
            if current.get("pid", -1) > 0 and current.get("port"):
                rows.append(current)
            current = {"proto": "tcp", "pid": int(line[1:] or -1), "process": "?", "host": "", "port": None}
        elif line.startswith("c") and current:
            current["process"] = line[1:]
        elif line.startswith("n") and current:
            host, port = split_hostport(line[1:])
            current["host"] = host
            current["port"] = port
    if current.get("port"):
        rows.append(current)
    return rows


def collect() -> list[dict]:
    if IS_WINDOWS:
        rows = listeners_windows()
    else:
        rows = listeners_ss()
        if not rows:
            rows = listeners_lsof()
    rows = [row for row in rows if row.get("port")]
    rows.sort(key=lambda row: (row["port"], row["proto"]))
    return rows


def kill(pid: int) -> bool:
    if pid <= 0:
        print("拿不到 PID，无法结束。")
        return False
    try:
        if IS_WINDOWS:
            completed = subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, text=True)
            if completed.returncode != 0:
                print(f"结束 PID {pid} 失败：{completed.stderr.strip() or completed.stdout.strip()}")
                return False
        else:
            os.kill(pid, signal.SIGTERM)
        print(f"已向 PID {pid} 发送结束信号。")
        return True
    except PermissionError:
        print(f"权限不足，结束 PID {pid} 需要管理员 / sudo。")
    except ProcessLookupError:
        print(f"PID {pid} 已经不存在了。")
    except OSError as error:
        print(f"结束 PID {pid} 出错：{error}")
    return False


def main() -> int:
    fix_stdout()
    parser = argparse.ArgumentParser(description="查询端口占用进程")
    parser.add_argument("port", nargs="?", type=int, help="只看某个端口")
    parser.add_argument("--kill", action="store_true", help="结束占用该端口的进程（需配合 port 参数）")
    parser.add_argument("--all", action="store_true", help="同时显示非本机地址的监听")
    args = parser.parse_args()

    if args.kill and args.port is None:
        print("--kill 需要同时给出端口号。")
        return 2

    rows = collect()
    if args.port is not None:
        rows = [row for row in rows if row["port"] == args.port]
    if not args.all:
        visible = [row for row in rows if row["host"] in ("0.0.0.0", "::", "*", "[::]", "127.0.0.1", "::1", "")]
        if visible:
            rows = visible

    if not rows:
        if args.port is not None:
            print(f"端口 {args.port} 当前没有监听进程。")
        else:
            print("没有发现监听端口。")
        return 0

    header = f"{'端口':>6}  {'协议':<5} {'PID':>7}  {'进程':<24} 监听地址"
    print(header)
    print("-" * len(header))
    for row in rows:
        print(f"{row['port']:>6}  {row['proto']:<5} {row['pid']:>7}  {row['process'][:24]:<24} {row['host']}")

    if args.kill:
        pids = sorted({row["pid"] for row in rows})
        for pid in pids:
            kill(pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
