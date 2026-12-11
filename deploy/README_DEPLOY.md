# Удалённый деплой в Tailscale / Публичный интернет и Полевой Uplink-ретранслятор

Команда **«Цундере» (`tech-tsundere`)** — продакшен-схема работы с БПЛА **«Геоскан Пионер Мини 2»**, позволяющая любому участнику из любой точки интернета в реальном времени наблюдать две бортовые камеры (`MAIN` + `OPT`), детекции **Ultralytics YOLO26**, телеметрию и управлять полётом/подвесом.

---

## Архитектура связи

```text
[Пионер Мини 2: 10.42.0.1:8866]
        │  Wi-Fi дрона (локальная подсеть 10.42.0.0/24, без системных прокси)
        ▼
[Полевой ноутбук / MacBook]  ──(iPhone USB / LTE / Tailscale)──►  [Сервер miwifi-rd04-srv.tail9832cb.ts.net]
  uplink_relay.py (~10 Гц)       POST /api/relay/push (HTTPS)       • tech-tsundere.service (:8080)
  (только stdlib Python 3)       ◄── очередь команд управления      • Live YOLO26 (CUDA / OpenVINO / CPU)
                                                                    • Tailscale Funnel / Cloudflare Tunnel
                                                                               │
                                                                               ▼
                                                           [Любой браузер в публичном интернете]
                                                           https://miwifi-rd04-srv.tail9832cb.ts.net
                                                           или https://*.trycloudflare.com
```

---

## 1. Деплой сервера одной командой (`deploy/deploy_tailscale.py`)

Скрипт автоматически:
1. Генерирует локальный ключ `~/.ssh/id_ed25519` (если его ещё нет) и прописывает его в `~/.ssh/authorized_keys` на сервере через `/usr/bin/expect` (пароль передаётся через `$env(SSH_PASS)` — спецсимволы полностью безопасны).
2. Проводит аппаратный аудит сервера (OS, CPU/ядра, RAM, NVIDIA GPU, Intel iGPU/NPU, статус `tailscale`).
3. Синхронизирует проект в `~/tech-tsundere`, создаёт `.venv`, ставит **CUDA PyTorch** (при наличии NVIDIA GPU) либо **CPU PyTorch + OpenVINO** (на `x86_64` Linux) с автоматическим экспортом `yolo26n` (и `yolo26x` при наличии ≥8 ГБ RAM или флага `--export-yolo26x`) в формат OpenVINO и оптимальными `OMP_NUM_THREADS` / `MKL_NUM_THREADS`.
4. Регистрирует и запускает systemd-сервис `/etc/systemd/system/tech-tsundere.service` (`Restart=always`, `RestartSec=2`) и проверяет `http://127.0.0.1:8080/healthz`.
5. По запросу публикует изолированный симулятор в интернет через **Tailscale Funnel** (`https://miwifi-rd04-srv.tail9832cb.ts.net`), а если Funnel отключён в ACL вашей сети — автоматически разворачивает **Cloudflare Quick Tunnel** (`tech-tsundere-tunnel.service`) и сохраняет актуальную публичную ссылку `https://*.trycloudflare.com` в `~/tech-tsundere/public_url.txt` для отображения в шапке Web UI.

### Запуск через переменные окружения (рекомендуется, без пароля в истории shell)

```bash
export DEPLOY_USER="ubuntu"
export DEPLOY_PASS="ВАШ_ПАРОЛЬ"

python3 deploy/deploy_tailscale.py \
    --host miwifi-rd04-srv.tail9832cb.ts.net \
    --port 8080 \
    --public funnel
```

### Запуск с флагами CLI

```bash
python3 deploy/deploy_tailscale.py \
    --host miwifi-rd04-srv.tail9832cb.ts.net \
    --user <USER> \
    --password '<PASS>' \
    --port 8080 \
    --public both \
    --upload-weights
```

Режимы `--public`:
- `funnel` — включает Tailscale Funnel (`https://miwifi-rd04-srv.tail9832cb.ts.net`), при недоступности ACL автоматически поднимает Cloudflare Quick Tunnel.
- `cloudflare` — сразу поднимает публичный HTTPS-туннель `https://*.trycloudflare.com`.
- `both` — одновременно включает Tailscale Funnel/Serve и Cloudflare Quick Tunnel.
- none (по умолчанию) — рабочая станция на IP интерфейса Tailscale. Если интерфейс недоступен, сервис слушает только 127.0.0.1.

Для удалённого входа задайте STATION_TOKEN в защищённом /etc/tech-tsundere.env и перезапустите сервис. Имя пользователя в браузере — operator, пароль — значение токена. Для полевого ретранслятора задайте отдельный RELAY_TOKEN на станции и на ноутбуке. Подключайте рабочие клиенты через доверенный HTTPS или закрытую сеть Tailscale.

Режимы funnel, cloudflare и both публикуют только симулятор с отдельным временным каталогом данных. При переходе со старого публичного деплоя на рабочую станцию уберите ранее настроенные публичные туннели к её порту.

---

## 2. Запуск полевого ретранслятора (`ground_station/gui/uplink_relay.py`)

На ноутбуке рядом с дроном:
1. Подключите **Wi-Fi** к точке доступа дрона `PioneerMini2_xxxx` (`10.42.0.1`) и убедитесь, что бортовой агент `drone_agent.py` запущен на порту `8866`.
2. Подключите **интернет** по второму интерфейсу (например, iPhone по USB-кабелю или LTE-модем). На macOS система автоматически маршрутизирует `10.42.0.0/24` в Wi-Fi дрона, а весь интернет-трафик — через USB-модем iPhone.
3. Запустите ретранслятор (не требует установки сторонних пакетов — чистый Python 3 stdlib):

```bash
# Через публичный HTTPS (Tailscale Funnel или Cloudflare Quick Tunnel):
python3 ground_station/gui/uplink_relay.py \
    --server http://100.74.154.125:8080 \
    --drone-host 10.42.0.1 \
    --drone-port 8866

# Или напрямую внутри Tailscale-сети:
python3 ground_station/gui/uplink_relay.py \
    --server http://100.74.154.125:8080 \
    --drone-host 10.42.0.1 \
    --drone-port 8866
```

### Программное использование из Python (`live_bridge.py`)

```python
from ground_station.gui.uplink_relay import UplinkRelayClient

relay = UplinkRelayClient()
relay.start(
    server_url="http://100.74.154.125:8080",
    drone_host="10.42.0.1",
    drone_port=8866,
    token="",
)
print(relay.get_status())
# ...
relay.stop()
```

---

## 3. Администрирование и диагностика на сервере

```bash
# Статус и живые логи основного веб-сервиса + YOLO26
sudo systemctl status tech-tsundere.service
sudo journalctl -u tech-tsundere.service -f

# Статус Tailscale Funnel
tailscale funnel status

# Статус и публичный URL резервного туннеля Cloudflare
sudo systemctl status tech-tsundere-tunnel.service
cat ~/tech-tsundere/public_url.txt
```
