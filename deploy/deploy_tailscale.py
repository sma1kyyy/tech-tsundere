#!/usr/bin/env python3
"""
Автоматический 1-командный деплой веб-сервиса и YOLO26-сервера Геоскан Пионер Мини 2
(tech-tsundere / «Цундере») на удалённый Linux-сервер в сети Tailscale
(`miwifi-rd04-srv.tail9832cb.ts.net` / `100.74.154.125`) с выходом в публичный интернет.

Выполняет за один запуск:
  1. SSH Key Bootstrap (генерация ~/.ssh/id_ed25519 + установка в authorized_keys через /usr/bin/expect
     с передачей пароля строго через переменную окружения $env(SSH_PASS)).
  2. Hardware & Compute Probe (OS, CPU/nproc/физические ядра, RAM, NVIDIA CUDA, Intel iGPU/NPU, Tailscale).
  3. Code Sync & Max-Power Virtualenv (rsync / tar over SSH -> ~/tech-tsundere, настройка .venv,
     CUDA PyTorch при наличии NVIDIA GPU либо CPU PyTorch + OpenVINO на x86_64 с автоэкспортом
     yolo26n / yolo26x в OpenVINO и оптимальными OMP_NUM_THREADS / MKL_NUM_THREADS).
  4. Systemd-сервис `tech-tsundere.service` (автозапуск, Restart=always, проверка /healthz).
  5. Публичный HTTPS-доступ к симулятору: Tailscale Funnel (`tailscale funnel --bg 8080`)
     + автоматический фоллбэк на Cloudflare Quick Tunnel (`tech-tsundere-tunnel.service`)
     с записью актуального URL в `~/tech-tsundere/public_url.txt` для отображения в шапке Web UI.

Пример запуска:
    python3 deploy/deploy_tailscale.py \
        --host miwifi-rd04-srv.tail9832cb.ts.net \
        --user ubuntu --port 8080 --public funnel
"""

from __future__ import annotations

import argparse
import base64
import getpass
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
SSH_BASE_OPTS = [
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "LogLevel=ERROR",
    "-o", "ServerAliveInterval=15",
    "-o", "ConnectTimeout=10",
]

TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")
TS_LOGIN_RE = re.compile(r"https://login\.tailscale\.com/\S+")


def log_step(step: str, msg: str) -> None:
    print(f"\n\033[1;36m[{step}]\033[0m \033[1m{msg}\033[0m", flush=True)


def log_info(msg: str) -> None:
    print(f"  -> {msg}", flush=True)


def log_ok(msg: str) -> None:
    print(f"  \033[1;32m[OK]\033[0m {msg}", flush=True)


def log_warn(msg: str) -> None:
    print(f"  \033[1;33m[WARN]\033[0m {msg}", flush=True)


def log_err(msg: str) -> None:
    print(f"  \033[1;31m[ERROR]\033[0m {msg}", file=sys.stderr, flush=True)


def tcp_reachable(host: str, port: int, timeout: float = 5.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_local_ed25519_key() -> Tuple[Path, str]:
    """Гарантирует наличие локального SSH-ключа ~/.ssh/id_ed25519 и возвращает (priv_path, pub_text)."""
    ssh_dir = Path.home() / ".ssh"
    ssh_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(ssh_dir, 0o700)
    except OSError:
        pass

    priv = ssh_dir / "id_ed25519"
    pub = ssh_dir / "id_ed25519.pub"

    if not priv.is_file() or not pub.is_file():
        log_info(f"Генерирую локальный ключ SSH Ed25519: {priv}")
        subprocess.run(
            ["ssh-keygen", "-t", "ed25519", "-N", "", "-f", str(priv), "-C", "tech-tsundere-deploy"],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    pub_text = pub.read_text(encoding="utf-8").strip()
    if not pub_text:
        raise RuntimeError(f"Пустой публичный ключ: {pub}")
    return priv, pub_text


class RemoteSession:
    """Управляет SSH/SCP/sudo-вызовами к удалённому серверу (ключ Ed25519 с фоллбэком на expect)."""

    def __init__(
        self,
        host: str,
        user: str,
        password: str = "",
        ssh_port: int = 22,
        identity_file: Optional[Path] = None,
    ) -> None:
        self.host = host
        self.user = user
        self.password = password
        self.ssh_port = int(ssh_port)
        self.identity_file = identity_file
        self.key_auth_ok = False
        self.expect_bin = shutil.which("expect") or "/usr/bin/expect"

    @property
    def target(self) -> str:
        return f"{self.user}@{self.host}"

    def _ssh_cmd_prefix(self, batch_mode: bool = True) -> List[str]:
        cmd = ["ssh", "-p", str(self.ssh_port), *SSH_BASE_OPTS]
        if batch_mode:
            cmd += ["-o", "BatchMode=yes"]
        if self.identity_file and self.identity_file.is_file():
            cmd += ["-i", str(self.identity_file)]
        return cmd

    def check_key_auth(self) -> bool:
        proc = subprocess.run(
            [*self._ssh_cmd_prefix(batch_mode=True), self.target, "echo __TSUNDERE_SSH_OK__"],
            capture_output=True,
            text=True,
            timeout=12,
        )
        ok = proc.returncode == 0 and "__TSUNDERE_SSH_OK__" in proc.stdout
        self.key_auth_ok = ok
        return ok

    def _run_via_expect(self, remote_cmd: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
        if not Path(self.expect_bin).is_file():
            raise RuntimeError(
                "Утилита /usr/bin/expect не найдена, а вход по SSH-ключу ещё не настроен."
            )
        if not self.password:
            raise RuntimeError(
                "Требуется пароль SSH (--password или переменная окружения DEPLOY_PASS) для первичной настройки."
            )

        env = dict(os.environ)
        env["SSH_PASS"] = self.password
        env["SSH_TARGET"] = self.target
        env["SSH_PORT"] = str(self.ssh_port)
        env["REMOTE_CMD"] = remote_cmd

        expect_script = f"""
log_user 1
set timeout {int(timeout)}
set tries 0
spawn ssh -p $env(SSH_PORT) -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ServerAliveInterval=15 $env(SSH_TARGET) $env(REMOTE_CMD)
expect {{
    -nocase "are you sure you want to continue connecting" {{
        send -- "yes\\r"
        exp_continue
    }}
    -nocase "password:" {{
        incr tries
        if {{$tries > 2}} {{
            exit 5
        }}
        send -- "$env(SSH_PASS)\\r"
        exp_continue
    }}
    -nocase "passcode:" {{
        incr tries
        if {{$tries > 2}} {{
            exit 5
        }}
        send -- "$env(SSH_PASS)\\r"
        exp_continue
    }}
    eof
}}
catch wait result
exit [lindex $result 3]
"""
        proc = subprocess.run(
            [self.expect_bin, "-"],
            input=expect_script,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout + 15,
        )
        if proc.returncode == 5:
            raise RuntimeError(f"Неверный SSH-пароль для {self.target} (отказ аутентификации).")
        return proc

    def bootstrap_ssh_key(self, pubkey_text: str) -> None:
        """Устанавливает локальный публичный ключ в ~/.ssh/authorized_keys на сервере."""
        if self.check_key_auth():
            log_ok(f"Беспарольный SSH-доступ к {self.target} уже активен.")
            return

        log_info(f"Устанавливаю публичный ключ Ed25519 на {self.target} через expect...")
        pub_b64 = base64.b64encode(pubkey_text.encode("utf-8")).decode("ascii")
        install_cmd = (
            "umask 077 && mkdir -p ~/.ssh && chmod 700 ~/.ssh && "
            "touch ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys && "
            f"PUB=$(printf '%s' {shlex.quote(pub_b64)} | base64 -d) && "
            '(grep -qxF "$PUB" ~/.ssh/authorized_keys || printf "%s\\n" "$PUB" >> ~/.ssh/authorized_keys) && '
            "echo __KEY_INSTALLED__"
        )
        proc = self._run_via_expect(install_cmd, timeout=30)
        if proc.returncode != 0 or "__KEY_INSTALLED__" not in proc.stdout:
            raise RuntimeError(
                f"Не удалось установить SSH-ключ на {self.target}: {(proc.stdout + proc.stderr)[-400:]}"
            )

        if self.check_key_auth():
            log_ok("SSH-ключ успешно установлен — дальнейшие шаги выполняются без пароля.")
        else:
            log_warn("Сервер отклонил вход по ключу (возможно, PubkeyAuthentication=no); продолжаю через expect.")

    def run_bash(
        self,
        script: str,
        timeout: int = 300,
        check: bool = True,
        stream: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        """Выполняет bash-скрипт на удалённом сервере, кодируя тело в base64 во избежание проблем с кавычками."""
        b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
        remote_cmd = f"printf '%s' {shlex.quote(b64)} | base64 -d | bash -e"

        if self.key_auth_ok:
            if stream:
                proc_live = subprocess.run(
                    [*self._ssh_cmd_prefix(batch_mode=True), self.target, remote_cmd],
                    text=True,
                    timeout=timeout,
                )
                completed = subprocess.CompletedProcess(
                    args=remote_cmd,
                    returncode=proc_live.returncode,
                    stdout="",
                    stderr="",
                )
            else:
                completed = subprocess.run(
                    [*self._ssh_cmd_prefix(batch_mode=True), self.target, remote_cmd],
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                )
        else:
            completed = self._run_via_expect(remote_cmd, timeout=timeout)

        if check and completed.returncode != 0:
            tail = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()[-800:]
            raise RuntimeError(f"Удалённая команда завершилась с кодом {completed.returncode}:\n{tail}")
        return completed

    def run_sudo(
        self,
        script: str,
        timeout: int = 180,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        """
        Безопасно выполняет привилегированный bash-скрипт через sudo на удалённом сервере.
        Пароль передаётся только через stdin в `sudo -S -p ''`, не попадая в аргументы процессов или файлы.
        """
        b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
        tmp_script = f"/tmp/tsundere_sudo_{os.getpid()}_{int(time.time() * 1000)}.sh"

        # 1. Создаём временный скрипт с правами 700
        prep_cmd = (
            f"umask 077 && printf '%s' {shlex.quote(b64)} | base64 -d > {shlex.quote(tmp_script)} "
            f"&& chmod 700 {shlex.quote(tmp_script)}"
        )
        self.run_bash(prep_cmd, timeout=25, check=True)

        # 2. Исполняем как root / NOPASSWD sudo / sudo -S со stdin
        exec_wrapper = (
            f"cleanup() {{ rm -f {shlex.quote(tmp_script)}; }}; trap cleanup EXIT; "
            f"if [ \"$(id -u)\" = \"0\" ]; then bash -e {shlex.quote(tmp_script)}; "
            f"elif sudo -n true 2>/dev/null; then sudo -n bash -e {shlex.quote(tmp_script)}; "
            f"else sudo -S -p '' bash -e {shlex.quote(tmp_script)}; fi"
        )

        if self.key_auth_ok:
            stdin_data = (self.password + "\n") if self.password else ""
            completed = subprocess.run(
                [*self._ssh_cmd_prefix(batch_mode=True), self.target, exec_wrapper],
                input=stdin_data,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        else:
            # Редкий фоллбэк, если sshd запрещает PubkeyAuthentication
            env_sudo = (
                f"cleanup() {{ rm -f {shlex.quote(tmp_script)}; }}; trap cleanup EXIT; "
                f"if [ \"$(id -u)\" = \"0\" ]; then bash -e {shlex.quote(tmp_script)}; "
                f"elif sudo -n true 2>/dev/null; then sudo -n bash -e {shlex.quote(tmp_script)}; "
                f"else printf '%s\\n' {shlex.quote(self.password)} | sudo -S -p '' bash -e {shlex.quote(tmp_script)}; fi"
            )
            completed = self._run_via_expect(env_sudo, timeout=timeout)

        if check and completed.returncode != 0:
            tail = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()[-800:]
            raise RuntimeError(
                f"Команда sudo завершилась с кодом {completed.returncode} "
                f"(проверьте права sudo / --password):\n{tail}"
            )
        return completed

    def scp_upload(self, local_file: Path, remote_path: str, timeout: int = 300) -> None:
        if self.key_auth_ok:
            scp_cmd = ["scp", "-P", str(self.ssh_port), *SSH_BASE_OPTS]
            if self.identity_file and self.identity_file.is_file():
                scp_cmd += ["-i", str(self.identity_file)]
            scp_cmd += [str(local_file), f"{self.target}:{remote_path}"]
            subprocess.run(scp_cmd, check=True, timeout=timeout)
            return

        env = dict(os.environ)
        env["SSH_PASS"] = self.password
        env["LOCAL_FILE"] = str(local_file)
        env["REMOTE_SPEC"] = f"{self.target}:{remote_path}"
        env["SSH_PORT"] = str(self.ssh_port)
        expect_scp = f"""
set timeout {int(timeout)}
spawn scp -P $env(SSH_PORT) -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR $env(LOCAL_FILE) $env(REMOTE_SPEC)
expect {{
    -nocase "password:" {{ send -- "$env(SSH_PASS)\\r"; exp_continue }}
    eof
}}
catch wait result
exit [lindex $result 3]
"""
        proc = subprocess.run(
            [self.expect_bin, "-"],
            input=expect_scp,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout + 15,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Ошибка SCP загрузки: {(proc.stdout + proc.stderr)[-400:]}")


# --------------------------------------------------------------------------- Step 2: Hardware Probe
PROBE_PYTHON_SCRIPT = r"""
import json, os, platform, re, shutil, subprocess

def sh(cmd):
    try:
        return subprocess.check_output(cmd, shell=True, text=True, stderr=subprocess.DEVNULL, timeout=6).strip()
    except Exception:
        return ""

os_pretty = platform.platform()
if os.path.isfile("/etc/os-release"):
    for line in open("/etc/os-release", encoding="utf-8", errors="ignore"):
        if line.startswith("PRETTY_NAME="):
            os_pretty = line.split("=", 1)[1].strip().strip('"')
            break

nproc = os.cpu_count() or 1
cpu_model = ""
if os.path.isfile("/proc/cpuinfo"):
    for line in open("/proc/cpuinfo", encoding="utf-8", errors="ignore"):
        if "model name" in line or "Hardware" in line or "Model" in line:
            cpu_model = line.split(":", 1)[-1].strip()
            if cpu_model:
                break
if not cpu_model:
    cpu_model = sh("lscpu | grep -i 'Model name' | cut -d: -f2") or platform.processor() or "Unknown CPU"

phys_cores = nproc
lscpu_out = sh("LC_ALL=C lscpu")
m_cps = re.search(r"Core\(s\) per socket:\s*(\d+)", lscpu_out)
m_sock = re.search(r"Socket\(s\):\s*(\d+)", lscpu_out)
if m_cps and m_sock:
    phys_cores = max(1, int(m_cps.group(1)) * int(m_sock.group(1)))

ram_total_gb = 0.0
ram_avail_gb = 0.0
if os.path.isfile("/proc/meminfo"):
    mem = open("/proc/meminfo", encoding="utf-8", errors="ignore").read()
    mt = re.search(r"MemTotal:\s*(\d+)\s*kB", mem)
    ma = re.search(r"MemAvailable:\s*(\d+)\s*kB", mem)
    if mt:
        ram_total_gb = round(int(mt.group(1)) / (1024 * 1024), 2)
    if ma:
        ram_avail_gb = round(int(ma.group(1)) / (1024 * 1024), 2)

home = os.path.expanduser("~")
du = shutil.disk_usage(home)
disk_free_gb = round(du.free / (1024 ** 3), 2)

nvidia_gpu = sh("nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader") if shutil.which("nvidia-smi") else ""
intel_dri = os.path.exists("/dev/dri/renderD128")
intel_npu = os.path.exists("/dev/accel/accel0")

has_venv = False
try:
    import venv, ensurepip  # noqa: F401
    has_venv = True
except Exception:
    has_venv = False

ts_ip = sh("tailscale ip -4 | head -n 1") if shutil.which("tailscale") else ""
ts_dns = ""
ts_state = ""
if shutil.which("tailscale"):
    raw_ts = sh("tailscale status --json")
    if raw_ts:
        try:
            ts_obj = json.loads(raw_ts)
            ts_state = str(ts_obj.get("BackendState", ""))
            dns = str((ts_obj.get("Self") or {}).get("DNSName", "")).rstrip(".")
            if dns:
                ts_dns = dns
        except Exception:
            pass

info = {
    "os_pretty": os_pretty,
    "kernel": sh("uname -sr"),
    "arch": platform.machine(),
    "cpu_model": cpu_model,
    "nproc": nproc,
    "physical_cores": phys_cores,
    "ram_total_gb": ram_total_gb,
    "ram_avail_gb": ram_avail_gb,
    "disk_free_gb": disk_free_gb,
    "remote_home": home,
    "nvidia_gpu": nvidia_gpu,
    "intel_dri": intel_dri,
    "intel_npu": intel_npu,
    "python_version": platform.python_version(),
    "has_venv": has_venv,
    "has_rsync": bool(shutil.which("rsync")),
    "has_curl": bool(shutil.which("curl")),
    "has_tailscale": bool(shutil.which("tailscale")),
    "tailscale_ip": ts_ip,
    "tailscale_dns": ts_dns,
    "tailscale_state": ts_state,
}
print("__PROBE_JSON__" + json.dumps(info))
"""


def probe_remote_hardware(session: RemoteSession) -> Dict[str, Any]:
    b64 = base64.b64encode(PROBE_PYTHON_SCRIPT.encode("utf-8")).decode("ascii")
    res = session.run_bash(f"printf '%s' {shlex.quote(b64)} | base64 -d | python3 -", timeout=30)
    for line in res.stdout.splitlines():
        if "__PROBE_JSON__" in line:
            raw = line.split("__PROBE_JSON__", 1)[1].strip()
            return json.loads(raw)
    raise RuntimeError(f"Не удалось разобрать вывод Hardware Probe:\n{res.stdout}")


def ensure_remote_system_deps(session: RemoteSession, probe: Dict[str, Any]) -> None:
    """Доустанавливает python3-venv / curl / rsync при их отсутствии на чистом Ubuntu/Debian/Fedora сервере."""
    if probe.get("has_venv") and probe.get("has_curl"):
        return

    log_info("Устанавливаю недостающие системные пакеты (python3-venv, curl, rsync)...")
    install_sh = """
if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq python3-venv python3-pip curl rsync ca-certificates libglib2.0-0
elif command -v dnf >/dev/null 2>&1; then
    dnf install -y python3 python3-pip curl rsync ca-certificates glib2
elif command -v pacman >/dev/null 2>&1; then
    pacman -Sy --noconfirm python python-pip curl rsync ca-certificates glib2
fi
"""
    session.run_sudo(install_sh, timeout=180)


# --------------------------------------------------------------------------- Step 3: Code Sync & Venv
def sync_project_code(
    session: RemoteSession,
    remote_app_dir: str,
    probe: Dict[str, Any],
    upload_weights: bool = False,
) -> None:
    """Синхронизирует проект в ~/tech-tsundere через rsync (или tar.gz поверх SSH)."""
    session.run_bash(f"mkdir -p {shlex.quote(remote_app_dir)}/pioneer_kit/received", timeout=20)

    local_rsync = shutil.which("rsync")
    if session.key_auth_ok and local_rsync and probe.get("has_rsync"):
        log_info(f"Синхронизация кода через rsync -> {session.target}:{remote_app_dir}")
        ssh_e = ["ssh", "-p", str(session.ssh_port), *SSH_BASE_OPTS]
        if session.identity_file and session.identity_file.is_file():
            ssh_e += ["-i", str(session.identity_file)]

        excludes = [
            ".venv",
            "venv",
            ".git",
            "__pycache__",
            "*.pyc",
            "*.pyo",
            ".DS_Store",
            "._*",
            ".pytest_cache",
            "runs",
            "*openvino_model",
            "pioneer_kit/received/*",
            "received/*",
            "public_url.txt",
        ]
        if not upload_weights:
            excludes.append("*.pt")

        rsync_cmd = [
            local_rsync,
            "-az",
            "--delete",
            "-e",
            " ".join(shlex.quote(p) for p in ssh_e),
        ]
        for pat in excludes:
            rsync_cmd += ["--exclude", pat]
        rsync_cmd += [f"{ROOT}/", f"{session.target}:{remote_app_dir}/"]

        env = dict(os.environ)
        env["COPYFILE_DISABLE"] = "1"
        proc = subprocess.run(rsync_cmd, env=env, capture_output=True, text=True, timeout=600)
        if proc.returncode == 0:
            log_ok("Код успешно синхронизирован через rsync.")
            return
        log_warn(f"rsync вернул код {proc.returncode}, переключаюсь на tar-архив поверх SSH...")

    # Универсальный фоллбэк через Python tarfile (исключает macOS ._* и лишние директории)
    log_info(f"Упаковка и загрузка проекта через tar.gz -> {session.target}:{remote_app_dir}")
    skip_dirs = {".venv", "venv", ".git", "__pycache__", ".pytest_cache", "runs"}

    def _tar_filter(ti: tarfile.TarInfo) -> Optional[tarfile.TarInfo]:
        rel_parts = Path(ti.name).parts
        if any(p in skip_dirs or p.endswith("openvino_model") for p in rel_parts):
            return None
        base = Path(ti.name).name
        if base in (".DS_Store", "public_url.txt") or base.startswith("._"):
            return None
        if base.endswith((".pyc", ".pyo")):
            return None
        if not upload_weights and base.endswith(".pt"):
            return None
        if len(rel_parts) >= 3 and rel_parts[0] == "pioneer_kit" and rel_parts[1] == "received":
            return None
        return ti

    with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tf:
        tmp_tar = Path(tf.name)

    try:
        with tarfile.open(tmp_tar, "w:gz") as tar:
            for item in sorted(ROOT.iterdir()):
                if item.name in skip_dirs or item.name.startswith("._"):
                    continue
                tar.add(item, arcname=item.name, filter=_tar_filter)

        remote_tar = f"/tmp/tsundere_sync_{os.getpid()}.tar.gz"
        session.scp_upload(tmp_tar, remote_tar, timeout=600)
        session.run_bash(
            f"tar -xzf {shlex.quote(remote_tar)} -C {shlex.quote(remote_app_dir)} && "
            f"rm -f {shlex.quote(remote_tar)} && "
            f"mkdir -p {shlex.quote(remote_app_dir)}/pioneer_kit/received",
            timeout=120,
        )
        log_ok("Код успешно загружен и распакован.")
    finally:
        tmp_tar.unlink(missing_ok=True)


def setup_remote_venv_and_models(
    session: RemoteSession,
    remote_app_dir: str,
    probe: Dict[str, Any],
    export_yolo26x: bool = False,
) -> Dict[str, Any]:
    """
    Создаёт ~/tech-tsundere/.venv, ставит аппаратно-ускоренный стек (CUDA PyTorch либо CPU PyTorch + OpenVINO),
    скачивает веса yolo26n.pt & yolo26x.pt и экспортирует OpenVINO модели на x86_64.
    """
    arch = str(probe.get("arch", ""))
    has_nvidia = bool(probe.get("nvidia_gpu"))
    is_x86 = arch in ("x86_64", "amd64")
    use_openvino = is_x86 and not has_nvidia
    auto_export_x = bool(export_yolo26x or float(probe.get("ram_total_gb") or 0.0) >= 7.5)

    if has_nvidia:
        accel_label = f"NVIDIA CUDA ({probe['nvidia_gpu']})"
    elif use_openvino:
        accel_label = "x86_64 OpenVINO + Multi-Core CPU / Intel iGPU / NPU"
    else:
        accel_label = f"{arch} PyTorch Multi-Core CPU"

    log_info(f"Целевой вычислительный профиль: {accel_label}")

    q_dir = shlex.quote(remote_app_dir)
    venv_setup_sh = f"""
cd {q_dir}
if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
.venv/bin/python -m pip install --upgrade --quiet pip setuptools wheel
"""
    if has_nvidia:
        venv_setup_sh += """
.venv/bin/pip install --upgrade --quiet torch torchvision
.venv/bin/pip install --upgrade --quiet "ultralytics>=8.4.0" opencv-python-headless numpy pillow PyYAML
"""
    elif use_openvino:
        venv_setup_sh += """
.venv/bin/pip install --upgrade --quiet torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    || .venv/bin/pip install --upgrade --quiet torch torchvision
.venv/bin/pip install --upgrade --quiet "ultralytics>=8.4.0" opencv-python-headless numpy pillow PyYAML openvino
"""
    else:
        venv_setup_sh += """
.venv/bin/pip install --upgrade --quiet torch torchvision
.venv/bin/pip install --upgrade --quiet "ultralytics>=8.4.0" opencv-python-headless numpy pillow PyYAML
.venv/bin/pip install --upgrade --quiet openvino || true
"""

    log_info("Установка зависимостей Python в ~/tech-tsundere/.venv (может занять 1-3 минуты при первом запуске)...")
    session.run_bash(venv_setup_sh, timeout=900)
    log_ok("Виртуальное окружение .venv готово.")

    # Подготовка весов yolo26n.pt & yolo26x.pt + OpenVINO экспорт и прогрев
    opt_threads = max(1, min(int(probe.get("physical_cores") or probe.get("nproc") or 4), 16))
    model_prep_py = f"""
import json, os, time
from pathlib import Path
import numpy as np

os.environ["OMP_NUM_THREADS"] = "{opt_threads}"
os.environ["MKL_NUM_THREADS"] = "{opt_threads}"
os.environ["YOLO_VERBOSE"] = "False"

import torch
from ultralytics import YOLO

root = Path({remote_app_dir!r})
os.chdir(root)

models_ready = []
for w in ("yolo26n.pt", "yolo26x.pt"):
    m = YOLO(w, task="detect")
    if (root / w).is_file():
        models_ready.append(w)

ov_exported = []
use_ov = {bool(use_openvino)!r}
export_x = {bool(auto_export_x)!r}
if use_ov:
    try:
        import openvino  # noqa: F401
        targets = ["yolo26n.pt"] + (["yolo26x.pt"] if export_x else [])
        for w in targets:
            ov_dir = root / w.replace(".pt", "_openvino_model")
            if not ov_dir.is_dir():
                YOLO(str(root / w), task="detect").export(format="openvino", half=False, imgsz=640)
            if ov_dir.is_dir():
                ov_exported.append(ov_dir.name)
    except Exception as exc:
        print("OV_EXPORT_WARN:", exc)

# Быстрый бенчмарк инференса на 1 тестовом кадре
bench_weights = ov_exported[0] if ov_exported else "yolo26n.pt"
bench_dev = "0" if torch.cuda.is_available() else "cpu"
bm = YOLO(str(root / bench_weights), task="detect")
dummy = np.zeros((480, 640, 3), dtype=np.uint8)
bm.predict(source=dummy, imgsz=640, device=bench_dev, verbose=False)
t0 = time.perf_counter()
bm.predict(source=dummy, imgsz=640, device=bench_dev, verbose=False)
bench_ms = round((time.perf_counter() - t0) * 1000.0, 1)

out = {{
    "cuda_available": torch.cuda.is_available(),
    "cuda_device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "",
    "models_ready": models_ready,
    "openvino_models": ov_exported,
    "bench_model": bench_weights,
    "bench_ms": bench_ms,
    "opt_threads": {opt_threads},
}}
print("__MODEL_JSON__" + json.dumps(out))
"""
    log_info("Проверка весов YOLO26 (yolo26n.pt, yolo26x.pt), OpenVINO-экспорт и прогревочный бенчмарк...")
    py_b64 = base64.b64encode(model_prep_py.encode("utf-8")).decode("ascii")
    res = session.run_bash(
        f"cd {q_dir} && printf '%s' {shlex.quote(py_b64)} | base64 -d | .venv/bin/python -",
        timeout=600,
    )
    for line in res.stdout.splitlines():
        if "__MODEL_JSON__" in line:
            summary = json.loads(line.split("__MODEL_JSON__", 1)[1].strip())
            log_ok(
                f"Модели готовы: {', '.join(summary['models_ready'])} | "
                f"OpenVINO: {summary['openvino_models'] or '—'} | "
                f"Тест {summary['bench_model']}: {summary['bench_ms']} мс/кадр (потоков: {opt_threads})"
            )
            return summary

    return {"opt_threads": opt_threads, "models_ready": [], "openvino_models": []}


# --------------------------------------------------------------------------- Step 4: Systemd Service
def install_systemd_service(
    session: RemoteSession,
    remote_user: str,
    remote_app_dir: str,
    port: int,
    opt_threads: int,
    public_simulator: bool,
    tailscale_ip: str,
) -> None:
    """Создаёт и запускает persistent systemd-юнит /etc/systemd/system/tech-tsundere.service."""
    server_host = "127.0.0.1"
    if not public_simulator and tailscale_ip:
        server_host = str(IPv4Address(tailscale_ip))
    simulator_flag = " --public-simulator" if public_simulator else ""
    unit_content = f"""[Unit]
Description=Tech-Tsundere Geoscan Pioneer Mini 2 Live YOLO26 GCS & Uplink Relay Server
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
Type=simple
User={remote_user}
WorkingDirectory={remote_app_dir}
Environment="PYTHONUNBUFFERED=1"
Environment="OMP_NUM_THREADS={opt_threads}"
Environment="MKL_NUM_THREADS={opt_threads}"
Environment="OPENBLAS_NUM_THREADS={opt_threads}"
Environment="NUMEXPR_NUM_THREADS={opt_threads}"
Environment="TORCH_NUM_THREADS={opt_threads}"
Environment="YOLO_VERBOSE=False"
Environment="PATH={remote_app_dir}/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
EnvironmentFile=-/etc/tech-tsundere.env
ExecStart={remote_app_dir}/.venv/bin/python -u ground_station/gui/server.py --host {server_host} --port {int(port)}{simulator_flag}
Restart=always
RestartSec=2
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
"""
    unit_b64 = base64.b64encode(unit_content.encode("utf-8")).decode("ascii")
    install_sh = f"""
printf '%s' {shlex.quote(unit_b64)} | base64 -d > /etc/systemd/system/tech-tsundere.service
chmod 644 /etc/systemd/system/tech-tsundere.service
systemctl daemon-reload
systemctl enable tech-tsundere.service
systemctl restart tech-tsundere.service
if command -v ufw >/dev/null 2>&1 && ufw status | grep -qi "Status: active"; then
    ufw allow in on tailscale0 to any port {int(port)} proto tcp >/dev/null 2>&1 || true
fi
"""
    session.run_sudo(install_sh, timeout=90)

    # Проверяем подъём HTTP API на адресе прослушивания сервиса
    verify_sh = f"""
for i in $(seq 1 24); do
    if curl -sf http://{server_host}:{int(port)}/healthz >/dev/null 2>&1; then
        curl -sf http://{server_host}:{int(port)}/healthz
        exit 0
    fi
    sleep 0.5
done
exit 1
"""
    proc = session.run_bash(verify_sh, timeout=30, check=False)
    if proc.returncode != 0:
        logs = session.run_sudo("journalctl -u tech-tsundere.service -n 50 --no-pager", check=False)
        raise RuntimeError(
            f"Сервис tech-tsundere.service не ответил на http://{server_host}:{port}/healthz.\n"
            f"Лог systemd:\n{logs.stdout}\n{logs.stderr}"
        )
    log_ok(f"tech-tsundere.service активен и отвечает на http://{server_host}:{port}/healthz")


# --------------------------------------------------------------------------- Step 5: Public Exposure
def setup_tailscale_funnel(
    session: RemoteSession,
    port: int,
    ts_dns: str,
) -> Tuple[Optional[str], str]:
    """
    Включает Tailscale Serve + Tailscale Funnel на порт `port`.
    Возвращает (https_url_or_None, diagnostic_note).
    """
    funnel_sh = f"""
if ! command -v tailscale >/dev/null 2>&1; then
    echo "__NO_TAILSCALE__"
    exit 0
fi
timeout 12 tailscale serve --bg --yes {int(port)} >/dev/null 2>&1 \
    || timeout 12 tailscale serve --bg {int(port)} >/dev/null 2>&1 || true

FUNNEL_OUT=$(timeout 15 tailscale funnel --bg --yes {int(port)} 2>&1 \
    || timeout 15 tailscale funnel --bg {int(port)} 2>&1 || true)
echo "__FUNNEL_CMD_OUT__"
printf '%s\n' "$FUNNEL_OUT"
echo "__FUNNEL_STATUS__"
tailscale funnel status 2>&1 || true
"""
    res = session.run_sudo(funnel_sh, timeout=60, check=False)
    combined = (res.stdout or "") + "\n" + (res.stderr or "")

    if "__NO_TAILSCALE__" in combined:
        return None, "CLI tailscale не установлен на сервере"

    status_part = combined.split("__FUNNEL_STATUS__", 1)[-1] if "__FUNNEL_STATUS__" in combined else combined
    funnel_active = (
        ("funnel on" in status_part.lower())
        and (f":{port}" in status_part or "127.0.0.1" in status_part or "localhost" in status_part)
        and ("not enabled" not in status_part.lower())
    )

    if funnel_active:
        url = f"https://{ts_dns}"
        return url, "Tailscale Funnel активен"

    m_link = TS_LOGIN_RE.search(combined)
    if m_link:
        return None, f"Tailscale Funnel не активирован в ACL вашей сети (ссылка включения: {m_link.group(0)})"
    return None, "Tailscale Funnel отключён в настройках Tailnet ACL или HTTPS-сертификатов"


def setup_cloudflare_quick_tunnel(
    session: RemoteSession,
    remote_user: str,
    remote_app_dir: str,
    port: int,
    arch: str,
) -> Optional[str]:
    """
    Скачивает официальный бинарник cloudflared, устанавливает systemd-сервис
    `tech-tsundere-tunnel.service` и извлекает публичный URL `https://*.trycloudflare.com`.
    """
    arch_norm = arch.lower()
    if arch_norm in ("x86_64", "amd64"):
        cf_asset = "cloudflared-linux-amd64"
    elif arch_norm in ("aarch64", "arm64"):
        cf_asset = "cloudflared-linux-arm64"
    elif arch_norm.startswith("arm"):
        cf_asset = "cloudflared-linux-arm"
    else:
        raise RuntimeError(f"Неподдерживаемая архитектура для cloudflared: {arch}")

    cf_url = f"https://github.com/cloudflare/cloudflared/releases/latest/download/{cf_asset}"
    tunnel_unit = f"""[Unit]
Description=Cloudflare Quick Tunnel for Tech-Tsundere Drone GCS
After=network-online.target tech-tsundere.service
Wants=network-online.target

[Service]
Type=simple
User={remote_user}
ExecStart=/usr/local/bin/cloudflared tunnel --no-autoupdate --url http://127.0.0.1:{int(port)}
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
"""
    unit_b64 = base64.b64encode(tunnel_unit.encode("utf-8")).decode("ascii")

    install_cf_sh = f"""
if [ ! -x /usr/local/bin/cloudflared ]; then
    curl -fsSL {shlex.quote(cf_url)} -o /tmp/cloudflared.bin
    chmod 755 /tmp/cloudflared.bin
    mv /tmp/cloudflared.bin /usr/local/bin/cloudflared
fi
printf '%s' {shlex.quote(unit_b64)} | base64 -d > /etc/systemd/system/tech-tsundere-tunnel.service
chmod 644 /etc/systemd/system/tech-tsundere-tunnel.service
systemctl daemon-reload
systemctl enable tech-tsundere-tunnel.service
START_EPOCH=$(date +%s)
systemctl restart tech-tsundere-tunnel.service
echo "__CF_EPOCH__$START_EPOCH"
"""
    log_info(f"Настраиваю Cloudflare Quick Tunnel ({cf_asset} -> tech-tsundere-tunnel.service)...")
    res = session.run_sudo(install_cf_sh, timeout=180)

    start_epoch = int(time.time()) - 5
    for line in res.stdout.splitlines():
        if "__CF_EPOCH__" in line:
            try:
                start_epoch = max(0, int(line.split("__CF_EPOCH__", 1)[1].strip()) - 2)
            except ValueError:
                pass

    # Ждём появления свежего https://*.trycloudflare.com в journalctl -u tech-tsundere-tunnel
    for _ in range(28):
        j_proc = session.run_sudo(
            f"journalctl -u tech-tsundere-tunnel.service --since '@{start_epoch}' --no-pager",
            timeout=20,
            check=False,
        )
        matches = [
            u for u in TRYCLOUDFLARE_RE.findall(j_proc.stdout or "")
            if u.lower() != "https://api.trycloudflare.com"
        ]
        if matches:
            return matches[-1]
        time.sleep(1.0)

    log_warn(f"Не удалось прочитать URL *.trycloudflare.com за 28 с (проверьте journalctl -u tech-tsundere-tunnel) в {remote_app_dir}")
    return None


def write_remote_public_url(session: RemoteSession, remote_app_dir: str, public_url: str) -> None:
    url_b64 = base64.b64encode((public_url.strip() + "\n").encode("utf-8")).decode("ascii")
    target_file = f"{remote_app_dir}/public_url.txt"
    session.run_bash(
        f"printf '%s' {shlex.quote(url_b64)} | base64 -d > {shlex.quote(target_file)}",
        timeout=15,
    )


# --------------------------------------------------------------------------- CLI Entrypoint
def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Автоматический деплой сервера Геоскан Пионер Мини 2 + Live YOLO26 (tech-tsundere) "
            "на удалённый Linux-узел Tailscale с выходом в публичный интернет."
        )
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("DEPLOY_HOST", "miwifi-rd04-srv.tail9832cb.ts.net"),
        help="Хост или IP удалённого сервера (по умолчанию: miwifi-rd04-srv.tail9832cb.ts.net или DEPLOY_HOST)",
    )
    parser.add_argument(
        "--fallback-ip",
        default=os.environ.get("DEPLOY_FALLBACK_IP", "100.74.154.125"),
        help="Резервный Tailscale IP, если MagicDNS недоступен локально (по умолчанию: 100.74.154.125)",
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("DEPLOY_USER", ""),
        help="SSH пользователь на удалённом сервере (или переменная окружения DEPLOY_USER)",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("DEPLOY_PASS", ""),
        help="SSH / sudo пароль (или переменная окружения DEPLOY_PASS)",
    )
    parser.add_argument(
        "--ssh-port",
        type=int,
        default=int(os.environ.get("DEPLOY_SSH_PORT", "22")),
        help="SSH порт удалённого сервера (по умолчанию: 22)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="HTTP порт веб-сервиса ground_station/gui/server.py (по умолчанию: 8080)",
    )
    parser.add_argument(
        "--public",
        choices=["funnel", "cloudflare", "both", "none"],
        default="none",
        help=(
            "Режим публикации в интернет: "
            "'funnel' (Tailscale Funnel с авто-фоллбэком на Cloudflare Quick Tunnel), "
            "'cloudflare' (Cloudflare Quick Tunnel), "
            "'both' (включить оба туннеля), "
            "'none' (только внутри сети Tailscale)"
        ),
    )
    parser.add_argument(
        "--upload-weights",
        action="store_true",
        help="Загрузить локальные веса yolo26*.pt с ноутбука вместо скачивания напрямую на сервере",
    )
    parser.add_argument(
        "--export-yolo26x",
        action="store_true",
        help="Принудительно экспортировать также тяжёлую модель yolo26x.pt в формат OpenVINO на x86_64",
    )
    parser.add_argument(
        "--remote-dir",
        default="tech-tsundere",
        help="Имя директории внутри домашней папки на сервере (по умолчанию: tech-tsundere -> ~/tech-tsundere)",
    )
    return parser


def main() -> int:
    args = build_arg_parser().parse_args()

    user = args.user.strip()
    if not user:
        if sys.stdin.isatty():
            user = input("Введите SSH-пользователя удалённого сервера: ").strip()
        if not user:
            log_err("Не указан SSH-пользователь! Передайте --user <USER> или переменную DEPLOY_USER.")
            return 2

    # 1. Проверяем сетевую доступность хоста и резервного Tailscale IP
    log_step("1/5", "Проверка связи и настройка беспарольного SSH-ключа (Ed25519)")
    connect_host = args.host.strip()
    if not tcp_reachable(connect_host, args.ssh_port, timeout=5.0):
        if args.fallback_ip and tcp_reachable(args.fallback_ip, args.ssh_port, timeout=5.0):
            log_warn(
                f"Хост {connect_host}:{args.ssh_port} не резолвится/недоступен; "
                f"подключаюсь по резервному Tailscale IP {args.fallback_ip}:{args.ssh_port}"
            )
            connect_host = args.fallback_ip
        else:
            log_err(
                f"Сервер недоступен ни по {connect_host}:{args.ssh_port}, "
                f"ни по {args.fallback_ip}:{args.ssh_port}. Проверьте подключение Tailscale!"
            )
            return 1

    priv_key, pub_key_text = ensure_local_ed25519_key()
    password = args.password
    session = RemoteSession(
        host=connect_host,
        user=user,
        password=password,
        ssh_port=args.ssh_port,
        identity_file=priv_key,
    )

    if not session.check_key_auth() and not password and sys.stdin.isatty():
        password = getpass.getpass(f"Пароль SSH/sudo для {user}@{connect_host}: ")
        session.password = password

    session.bootstrap_ssh_key(pub_key_text)

    # 2. Аппаратный аудит сервера
    log_step("2/5", "Аудит аппаратных ресурсов и сетевого стека сервера (Hardware & Compute Probe)")
    probe = probe_remote_hardware(session)
    log_info(f"ОС / Ядро:       {probe['os_pretty']} ({probe['kernel']}, {probe['arch']})")
    log_info(
        f"Процессор:       {probe['cpu_model']} "
        f"({probe['physical_cores']} физ. ядер / {probe['nproc']} потоков)"
    )
    log_info(
        f"Память / Диск:   RAM {probe['ram_total_gb']} ГБ (свободно {probe['ram_avail_gb']} ГБ) | "
        f"Диск свободно {probe['disk_free_gb']} ГБ"
    )
    log_info(
        f"Ускорители:      NVIDIA={probe['nvidia_gpu'] or 'нет'} | "
        f"Intel DRI={probe['intel_dri']} | Intel NPU={probe['intel_npu']}"
    )
    log_info(
        f"Python / TS:     Python {probe['python_version']} | "
        f"Tailscale IP={probe['tailscale_ip'] or '—'} | DNS={probe['tailscale_dns'] or '—'}"
    )
    ensure_remote_system_deps(session, probe)

    # 3. Синхронизация кода и сборка окружения с аппаратным ускорением
    remote_home = str(probe["remote_home"]).rstrip("/")
    remote_dir_clean = args.remote_dir.strip().strip("/") or "tech-tsundere"
    remote_app_dir = (
        remote_dir_clean if remote_dir_clean.startswith("/") else f"{remote_home}/{remote_dir_clean}"
    )

    log_step("3/5", f"Синхронизация проекта и настройка ускоренного YOLO26 окружения ({remote_app_dir})")
    sync_project_code(
        session=session,
        remote_app_dir=remote_app_dir,
        probe=probe,
        upload_weights=args.upload_weights,
    )
    model_info = setup_remote_venv_and_models(
        session=session,
        remote_app_dir=remote_app_dir,
        probe=probe,
        export_yolo26x=args.export_yolo26x,
    )

    # 4. Systemd сервис tech-tsundere.service
    log_step("4/5", f"Установка и запуск systemd-сервиса tech-tsundere.service (порт {args.port})")
    # Если пароль не вводился ранее (вход был по ключу), а sudo требует пароль — спросим в TTY
    need_sudo_pass = session.run_bash(
        'if [ "$(id -u)" = "0" ] || sudo -n true 2>/dev/null; then echo NO; else echo YES; fi',
        timeout=15,
    ).stdout.strip()
    if need_sudo_pass == "YES" and not session.password and sys.stdin.isatty():
        session.password = getpass.getpass(f"Пароль sudo для {user}@{connect_host}: ")

    install_systemd_service(
        session=session,
        remote_user=user,
        remote_app_dir=remote_app_dir,
        port=args.port,
        opt_threads=int(model_info.get("opt_threads") or 4),
        public_simulator=args.public != "none",
        tailscale_ip=str(probe.get("tailscale_ip") or ""),
    )

    # 5. Публикация в интернет (Tailscale Funnel + Cloudflare Quick Tunnel fallback)
    log_step("5/5", f"Настройка публичного HTTPS-доступа в интернет (режим: {args.public})")
    ts_dns = (
        probe.get("tailscale_dns")
        or (args.host if args.host.endswith(".ts.net") else "miwifi-rd04-srv.tail9832cb.ts.net")
    )
    ts_ip = probe.get("tailscale_ip") or args.fallback_ip or connect_host

    funnel_url: Optional[str] = None
    cloudflare_url: Optional[str] = None

    if args.public in ("funnel", "both"):
        funnel_url, funnel_note = setup_tailscale_funnel(session, args.port, ts_dns)
        if funnel_url:
            log_ok(f"{funnel_note}: {funnel_url}")
        else:
            log_warn(f"{funnel_note}")

    need_cloudflare = (
        args.public in ("cloudflare", "both")
        or (args.public == "funnel" and not funnel_url)
    )
    if need_cloudflare:
        if args.public == "funnel" and not funnel_url:
            log_info("Автоматический фоллбэк: запускаю публичный туннель Cloudflare Quick Tunnel...")
        cloudflare_url = setup_cloudflare_quick_tunnel(
            session=session,
            remote_user=user,
            remote_app_dir=remote_app_dir,
            port=args.port,
            arch=str(probe.get("arch", "x86_64")),
        )
        if cloudflare_url:
            log_ok(f"Cloudflare Quick Tunnel активен: {cloudflare_url}")

    primary_public_url = ""
    if args.public == "cloudflare" and cloudflare_url:
        primary_public_url = cloudflare_url
    elif funnel_url:
        primary_public_url = funnel_url
    elif cloudflare_url:
        primary_public_url = cloudflare_url

    if primary_public_url:
        write_remote_public_url(session, remote_app_dir, primary_public_url)
        log_ok(f"Публичный URL записан в {remote_app_dir}/public_url.txt -> {primary_public_url}")

    tailnet_http_url = f"http://{ts_dns}:{args.port}"
    tailnet_ip_url = f"http://{ts_ip}:{args.port}"
    relay_target = primary_public_url or tailnet_http_url

    print("\n" + "=" * 78)
    print("\033[1;32mДЕПЛОЙ TECH-TSUNDERE УСПЕШНО ЗАВЕРШЁН!\033[0m")
    print("=" * 78)
    if funnel_url:
        print(f"  Публичный интернет (Tailscale Funnel): {funnel_url}")
    if cloudflare_url:
        print(f"  Публичный интернет (Cloudflare HTTPS): {cloudflare_url}")
    print(f"  Доступ внутри Tailscale (MagicDNS):    {tailnet_http_url}")
    print(f"  Доступ внутри Tailscale (IPv4):        {tailnet_ip_url}")
    print("-" * 78)
    print("  Команда запуска ретранслятора на полевом ноутбуке (Wi-Fi дрона + интернет):")
    print(
        f"    python3 ground_station/gui/uplink_relay.py \\\n"
        f"        --server {relay_target} --drone-host 10.42.0.1 --drone-port 8866"
    )
    print("=" * 78, flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log_err("Деплой прерван пользователем.")
        sys.exit(130)
    except Exception as exc:
        log_err(str(exc))
        sys.exit(1)
