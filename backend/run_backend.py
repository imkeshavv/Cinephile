"""Reliable ORBIT backend launcher with Windows socket diagnostics."""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys

import uvicorn


def _find_listening_pids(port: int) -> list[str]:
    """Return PIDs currently listening on the given TCP port on Windows."""
    if os.name != "nt":
        return []
    try:
        out = subprocess.check_output(
            ["netstat", "-ano", "-p", "TCP"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
    except Exception:
        return []
    pids: list[str] = []
    target = f":{port}"
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(target) and parts[3].upper() == "LISTENING":
            pid = parts[4]
            if pid not in pids:
                pids.append(pid)
    return pids


def _is_port_excluded_windows(port: int) -> bool:
    """Check whether TCP port falls in a Windows excluded port range."""
    if os.name != "nt":
        return False
    try:
        out = subprocess.check_output(
            ["netsh", "interface", "ipv4", "show", "excludedportrange", "protocol=tcp"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
    except Exception:
        return False
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            start_p, end_p = int(parts[0]), int(parts[1])
            if start_p <= port <= end_p:
                return True
    return False


def _preflight_socket_check(host: str, port: int) -> None:
    """Verify the target host:port can be bound; print clear diagnostics and exit on error."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        except OSError:
            pass
    try:
        sock.bind((host, port))
        sock.close()
    except OSError as exc:
        try:
            sock.close()
        except OSError:
            pass
        winerr = getattr(exc, "winerror", exc.errno)
        pids = _find_listening_pids(port)
        excluded = _is_port_excluded_windows(port)

        print(f"[ORBIT:BACKEND] Startup failed on {host}:{port}", file=sys.stderr)
        print(f"[ORBIT:BACKEND] OS Error (code={winerr}): {exc}", file=sys.stderr)
        if pids:
            print(
                f"[ORBIT:BACKEND] Port {port} is already occupied by PID(s): {', '.join(pids)}.",
                file=sys.stderr,
            )
            print(
                f"[ORBIT:BACKEND] Action: Stop the existing process (taskkill /PID {pids[0]} /F) "
                f"or reuse the already-running ORBIT backend.",
                file=sys.stderr,
            )
        elif excluded or winerr == 10013:
            print(
                f"[ORBIT:BACKEND] Port {port} is blocked/reserved by Windows "
                "(excluded port range, Hyper-V/WinNAT, or socket access denied).",
                file=sys.stderr,
            )
            print(
                "[ORBIT:BACKEND] Action: Run 'netsh interface ipv4 show excludedportrange protocol=tcp' "
                "or start on an available port via --port / ORBIT_PORT and update NEXT_PUBLIC_API_BASE_URL.",
                file=sys.stderr,
            )
        else:
            print(
                f"[ORBIT:BACKEND] Action: Verify interface {host} is available and port {port} is free.",
                file=sys.stderr,
            )
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start ORBIT FastAPI backend.")
    parser.add_argument("--host", default=os.getenv("ORBIT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("ORBIT_PORT", "8000")))
    parser.add_argument("--reload", action="store_true", help="Enable Uvicorn auto-reload")
    args = parser.parse_args()

    _preflight_socket_check(args.host, args.port)
    print(f"[ORBIT:BACKEND] Binding verified on http://{args.host}:{args.port}")
    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
