# ПОЛНАЯ ТЕХНИЧЕСКАЯ СВОДКА ПРОЕКТА (`PROJECT HANDOFF SPECIFICATION`)

> **Назначение документа:** Полный инженерный контекст проекта для передачи внешней LLM / разработчикам на доработку, рефакторинг или расширение функционала без потери контекста и без нарушения критических инвариантов безопасности физического БПЛА.
>
> **Репозиторий:** `https://github.com/sma1kyyy/tech-tsundere`  
> **Соревнование:** «Технологический суверенитет 2026» (Сириус), направление «Беспилотные технологии»  
> **Кейс:** «Обнаружение и картографирование мусора»  
> **Команда:** «Цундере» (6 участников; **важное ограничение от команды:** не вводить вымышленных брендов типа «EcoScout» и не добавлять таблицы ролей участников — фокус строго на инженерной реализации кейса).  
> **Объём кодовой базы:** ~14 343 строк Python 3.12 + HTML5/CSS3/ES2024 SPA (21 модуль, 22 автотеста `unittest` — 100% PASS, проверено в реальных полётах на живом БПЛА).

---

## 1. Суть кейса, ограничения площадки и требования

1. **Задача кейса:** Автономный (и полуавтоматический) облёт закрытой площадки без GPS на образовательном квадрокоптере **«Геоскан Пионер Мини 2»**, съёмка местности, передача кадров на вычислительную станцию, построение общей карты (ортофотоплана `mosaic.jpg` и векторного 2D-плана комнаты `room_map.jpg` / живого радара), распознавание объектов мусора с помощью нейросети семейства **Ultralytics YOLO26** (`YOLO26x` / `YOLO26n`), вырезание кропов-иконок каждого найденного объекта (`crops/*.jpg`) и нанесение их на карту с метрическими координатами $(X, Y)$ в метрах, экспортом в `GeoJSON` / `CSV` и расчётом реальной погрешности полёта (Loop Closure Error & RMSE).
2. **Физические параметры полётной зоны (жёсткие ограничения):**
   - Закрытая сетчатая клетка **`3.0 × 3.0 × 3.0 м`**, GPS отсутствует (`NavSystem.OPT` — оптический поток + лазерный ToF).
   - Максимально допустимый по регламенту набор высоты: **`≤ 2.5 м`**.
   - Наши программные лимиты безопасности на борту:
     - Рабочая высота облёта: **`1.20 – 1.80 м`** (по умолчанию в UI `1.30 м`, максимум в миссии `2.05 м`, аварийный потолок `MAX_Z_GUARD_M = 2.20 м`).
     - Горизонтальный геофенсинг: **`MAX_XY_GUARD_M = 1.00 м`** от точки взлёта, координаты зон облёта зажаты в безопасный квадрат **`±0.50 .. ±0.60 м`** (запас ~`0.90–1.00 м` до каждой сетки с учётом радиуса защиты винтов `0.14 м`).
     - Крейсерская скорость перемещения в клетке: **`0.25 м/с`**, постоянный курс `yaw = yaw0` без быстрых разворотов.
3. **Нейросеть и данные:**
   - Основная модель высокой точности: **Ultralytics `YOLO26x`** (`55.7M` параметров, `193.9 GFLOPs`, `57.5 mAP50-95` на COCO, NMS-free архитектура 2026 года без DFL, улучшенная детекция мелких объектов `STAL`).
   - Лёгкая модель для высоких FPS на слабом железе / edge-устройствах: **`YOLO26n`** (`5.3 МБ`), а также квантованный экспорт **`yolo26x_int8_openvino_model`** под Intel NPU / OpenVINO CPU.
   - Готового датасета по условиям кейса нет: в проект встроен инструмент сбора собственного датасета с видео дрона (`ground_station/vision/dataset_builder.py` — отбор резких кадров фильтром Лапласиана и межкадрового различия) и модуль дообучения (`ground_station/vision/detector_yolo26.py`).

---

## 2. Аппаратная платформа БПЛА и КРИТИЧЕСКИЕ особенности PioneerOS (НЕ ЛОМАТЬ!)

Эти факты добыты и проверены непосредственно на живом железе **«Геоскан Пионер Мини 2»** — любая доработка кода **обязана** их сохранять:

### 2.1. Железо и ОС на борту дрона
- **SoC:** 8-ядерный Rockchip **RK3576** (ARM64), 4 ГБ ОЗУ, NPU 6 TOPS, 32 ГБ eMMC.
- **ОС:** PioneerOS (Ubuntu 24.04 ARM64), Python `3.12`, `pioneer_sdk2 == 0.16.1`.
- **Сеть дрона:** Wi-Fi точка доступа `PMINI2-*` / `mini2-*`, IP борта всегда **`10.42.0.1`**, SSH `pioneermini@10.42.0.1` (штатный пароль из документации Геоскан). Автопилот слушает локально на борту TCP `127.0.0.1:20556` (снаружи `10.42.0.1:20556`).
- **Две физические камеры на борту (работают ОДНОВРЕМЕННО через GStreamer `shmsink`):**
  1. **`CameraType.MAIN` (`OV13B10`, 13 Мп, цветная, на 1-осевом сервоподвесе):**
     - Системный `media-server.service` (`mediamtx` от пользователя `pioneermini`) читает `/dev/video44` (`1280×720@30` NV12 -> кроп `1080×720`) и раздаёт кадры в shared memory сокет **`/tmp/maincamera`**.
     - Разрешение программного потока SDK: **`1080 × 720` BGR @ 20–30 FPS** (горизонтальный FOV ~`70°`).
  2. **`CameraType.OPT` (`OV9281`, global shutter, монохромная, жёстко закреплена на днище строго вниз `−90°`):**
     - Системный `media-server.service` читает `/dev/video47` (`1280×800@30` NV12) и раздаёт в shared memory сокет **`/tmp/optcamera`**.
     - Поскольку `shmsink` мультиклиентский, параллельное открытие `Camera(CameraType.OPT)` в нашем `drone_agent.py` отдаёт живой поток **`1280 × 800` @ ~55 FPS** (горизонтальный FOV ~`84°`, всегда строгий надир `−90°`) **без малейшего конфликта** с системным процессом оптического позиционирования!
     - **Важно:** Не передавать поток `OPT` во второй `ImageViewer().imshow("OPT", ...)`, чтобы не вызывать конкуренцию за аппаратные слоты H.264-кодировщика `mpph264enc` на RK3576 (один слот уже занят оптическим потоком, второй — `ImageViewer("MAIN")`). Вместо этого `OPT` отдаётся напрямую по HTTP JPEG / MJPEG (`:8866/snapshot/opt.jpg`, `:8866/stream/opt.mjpeg`) с задержкой `< 40 мс`.
- **Лазерный дальномер:** ToF `VI5300` (до 4 м), читается через `drone.get_dist_sensor_data()` (в метрах).

### 2.2. Семь найденных на реальном дроне багов и ловушек прошивки/SDK (уже решены в коде)

1. **Баг сервопривода №1 — `/usr/bin/pwm-servo` отвергает `float` (`Invalid numbers: '-80.0 0'`):**
   - В `pioneer_sdk2/modules/servo.py` метод `ServoCamera.set_angle(angle: float, priority)` отправляет в UNIX-сокет `/tmp/servo.sock` строку `f"{angle} {priority.value}\n"`.
   - Если передать Python `float` (например, `-80.0`), отправляется `"-80.0 0\n"`, а системный демон `/usr/bin/pwm-servo` (`pwm-servo.service`) парсит только целые числа и отвергает пакет с ошибкой `Invalid numbers: '-80.0 0'`!
   - **Инвариант:** В `ServoCamera.set_angle(...)` **ВСЕГДА** передавать `int(round(angle))`!
2. **Баг сервопривода №2 — конфликт с `servo-rc-trigger.service` и система углов Геоскан:**
   - На PioneerOS по умолчанию запущен системный скрипт `servo-rc-trigger.service` (`/opt/scripts/servo_rc_trigger.py`), который слушает канал пульта и принудительно шлёт `servo.set_angle(0, ServoPriority.HIGH)`, сбрасывая камеру в положение `0°` (вперёд).
   - **Инвариант:** При старте агента (`bootstrap_agent`) мы останавливаем `servo-rc-trigger.service` (`sudo systemctl stop servo-rc-trigger.service`) И держим на борту фоновый поток `_servo_hold_loop` (`2.5 Гц`, каждые `0.40 с` отправляет `int`-угол с `ServoPriority.HIGH`).
   - **Система отсчёта углов подвеса Пионер Мини 2 (`[-80..+30]`):**
     - **`-80`** = строго вертикально вниз (`−90°` к горизонту, надир);
     - **`0`** = на `10°` ниже горизонта;
     - **`+10`** = строго по горизонту (`0°`);
     - **`+30`** = на `20°` выше горизонта.
     - Формула физического угла наклона луча камеры вниз от горизонта: `depression_deg = 10.0 - gimbal_deg`.
3. **Баг `/dev/shm` при закрытии SSH (`shm_open failed on /shmpipe...`):**
   - `media-server.service` работает от пользователя `pioneermini`. В Ubuntu 24.04 `systemd-logind` (`RemoveIPC=yes`) при закрытии пользовательской SSH-сессии удаляет сегменты `/dev/shm/shmpipe.*`, ломая GStreamer-захват камер.
   - **Инвариант:** `live_bridge.py` (`bootstrap_agent`) перезапускает `media-server` и запускает `drone_agent.py` внутри **постоянно открытой SSH-сессии** (с фоновым потоком `_drain_ssh`, вычитывающим `stdout`, чтобы буфер pipe 64 КБ никогда не заблокировал `print` агента).
4. **Занятый порт `8766` на борту:**
   - На `10.42.0.1:8766` уже висит системный Python-процесс PioneerOS. Наш бортовой агент `drone_agent.py` работает на свободном порту **`8866`** (`transfer.py` использует `8765`).
5. **Зависание `takeoff()` и `land()` при `wait_callback=True` в `pioneer_sdk2 0.16.1`:**
   - `drone.arm()` требует `wait_callback=True`, но `drone.takeoff()` и `drone.land()` при `wait_callback=True` зависают навечно в ожидании callback-события.
   - **Инвариант:** Вокруг `takeoff()` и `land()` временно переключать `drone.wait_callback = False` (`_send_nowait`) и опрашивать `drone.get_fly_state()` (`ON_LAND` / `ARMED` / `IN_SKY`).
6. **Обнуление координат `NavSystem.OPT` при взлёте и разовые `NavSystem(None)`:**
   - В режиме `OPT` автопилот обнуляет локальные `(X, Y)` в момент отрыва от земли. Если запомнить `home` до взлёта, сразу после `IN_SKY` старые координаты дадут ложный выход за геофенсинг на 2–4 метра.
   - **Инвариант:** До взлёта замеряем только `ground_z`, а точку старта `self.home = (air_x, air_y, ground_z)` и курс носа `self.yaw0 = get_local_yaw_lps()` фиксируем **только после** подтверждения `IN_SKY` + `0.8 с` стабилизации! Чтение `get_nav_system(update=True)` обёрнуто в `_safe_get_nav_system()` с повтором при `ValueError: None is not a valid NavSystem`.
7. **Связанная система координат FLU (почему без матрицы поворота дрон улетает боком в сетку) и мягкая посадка:**
   - В `pioneer_sdk2` локальные оси при `yaw = 0°` соответствуют **FLU (Forward-Left-Up)**: `+X` — вперёд по носу, `+Y` — **влево** от носа, `+Z` — вверх, `+yaw` — поворот против часовой стрелки (CCW).
   - Если оператор поставил дрон в клетку под произвольным курсом `yaw0`, экранные координаты зоны `(fwd_m, right_m)` («вперёд по камере», «вправо от камеры») переводятся в смещения SDK `(dx, dy)` ортогональным поворотом `nose_to_sdk_offset(fwd_m, right_m, yaw0_deg)`:
     ```python
     body_x = fwd_m
     body_y = -right_m
     rad = math.radians(yaw0_deg)
     dx = body_x * math.cos(rad) - body_y * math.sin(rad)
     dy = body_x * math.sin(rad) + body_y * math.cos(rad)
     ```
   - **Двухступенчатая мягкая посадка `_soft_land()` (НИКОГДА не вызывать `disarm()` в воздухе!):**
     1. Гашение горизонтальной скорости на текущей высоте (`0.65 с`).
     2. Плавное позиционное снижение со скоростью `0.25 м/с` до высоты **`0.55 м`** над полом (контроль по лазерному ToF `dist_m` и `pos[2] - ground_z`).
     3. Стабилизация `0.70 с` на `0.55 м` над полом.
     4. Штатная команда `land()` с полуметровой высоты и ожидание `ON_LAND`.

---

## 3. Трёхуровневая распределённая архитектура системы

Система работает как локально (один ноутбук + дрон), так и в распределённом облачном контуре через Tailscale и публичный интернет:

```text
┌─────────────────────────────────────────────────────────────────────────────┐
│ УРОВЕНЬ 1: БОРТ БПЛА «Геоскан Пионер Мини 2» (10.42.0.1:8866, RK3576)      │
│  • pioneer_kit/drone_agent.py (v3-dualcam-softland)                         │
│  • Камера 1 MAIN (OV13B10 1080x720) + Сервоподвес (2.5 Гц int HIGH hold)    │
│  • Камера 2 OPT  (OV9281  1280x800, фиксированный надир -90°, ~56 FPS)      │
│  • FLU-навигация по носу (yaw0), микро-шаги nudge, мягкая посадка 0.55м     │
│  • Сохранение пар кадров frame_XXX.jpg + opt_XXX.jpg в outbox/<run_id>/     │
└───────────────────────────────▲─────────────────────────────────────────────┘
                                │ Wi-Fi дрона (10.42.0.0/24, интерфейс en0)
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ УРОВЕНЬ 2: ПОЛЕВОЙ НОУТБУК (MacBook Air M-series, 127.0.0.1:8080)           │
│  • en0 -> Wi-Fi дрона (10.42.0.1) | en7 -> Интернет (USB-модем iPhone)      │
│  • ground_station/gui/server.py + live_bridge.py + uplink_relay.py          │
│  • Сканирование Wi-Fi эфира вокруг Mac (Swift CoreWLAN) и автодеплой агента │
│  • Сжатие кадров до 640px (~35 КБ за 2 камеры) и ~10 Гц ретрансляция в      │
│    облако + приём команд управления и Wi-Fi подключения с облачного сайта   │
│  • Локальный фоллбэк ИИ: YOLO26x / YOLO26n на Apple Silicon GPU (mps, 70мс) │
└───────────────────────────────▲─────────────────────────────────────────────┘
                                │ Tailscale WireGuard P2P (100.74.154.125:8080)
                                ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ УРОВЕНЬ 3: ОБЛАЧНЫЙ GPU-СЕРВЕР (miwifi-rd04-srv.tail9832cb.ts.net:8080)     │
│  • Fedora Linux 43, AMD Ryzen 7 4800H (16 потоков), NVIDIA RTX 2060 (6 ГБ)  │
│  • Путь на сервере: /opt/tech-tsundere (.venv Python 3.12 + PyTorch CUDA)   │
│  • Systemd: tech-tsundere.service + tech-tsundere-tunnel.service            │
│  • Асинхронный инференс YOLO26x на cuda:0 (~30-40 мс/кадр, ~18.5 FPS видео) │
│  • Встроенный 3D-симулятор 2 камер (sim_engine.py) при выключенном дроне    │
│  • Доступен в Tailscale (:8080) и из публичного интернета по HTTPS-туннелю  │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Четыре автоматических режима `DroneBridge` (`ground_station/gui/live_bridge.py`):
1. **`direct`** — сервер запущен прямо на ноутбуке, подключённом по Wi-Fi к `10.42.0.1:8866`.
2. **`relay` (приёмник на облачном сервере)** — принимает `POST /api/relay/push` от полевого Mac (оба видеопотока `MAIN` + `OPT`, телеметрию дрона и список Wi-Fi сетей вокруг Mac), гоняет `YOLO26x` на `RTX 2060` (`cuda:0`) и отправляет обратно команды оператора (`/gimbal`, `/flight/nudge`, `/mission/start`, `/mission/stop`, `/host/wifi/connect`, `/host/drone/connect`).
3. **`simulator` (`PioneerSimulator` в `sim_engine.py`)** — честный 3D-перспективный рендер клетки `3×3×3 м` для обеих камер (`MAIN` с наклоном подвеса `−80°..+30°` и видимой 3D-сеткой ограждения + `OPT −90°`), работает на публичном сервере, пока физический дрон не подключён (и автоматически выключается при приходе живых данных с дрона).
4. **`offline`** — ожидание подключения со стилизованными standby-кадрами в обоих видеопотоках.

---

## 4. Полная карта файлов репозитория

```text
tech-tsundere/
├── pioneer_kit/                         # Бортовой стек и классический CLI-пайплайн сшивки
│   ├── drone_agent.py     (1684 строки) # Главный бортовой HTTP-демон (:8866): MAIN+OPT камеры,
│   │                                    # 2.5 Гц int-сервоподвес, FLU-полёт по зонам, nudge, _soft_land, /runs
│   ├── board.py            (439 строк)  # CLI-полёт по room.json, запись telemetry.csv + SHA-256 кадров
│   ├── route.py            (124 строки) # Расчёт сетки облёта (auto/five/nine) с перекрытием 50–85%
│   ├── start.py             (45 строк)  # CLI точка входа на борту (serve | camera | plan | fly)
│   ├── transfer.py         (283 строки) # HTTP-синхронизация вылетов с проверкой SHA-256 + автосшивка
│   ├── stitch.py           (151 строка) # Сшивка ортофотоплана: SIFT + RANSAC + distanceTransform feathering
│   ├── room.json / room.test.json       # Конфиги геометрии площадки 3.0×3.0×3.0 м
│   └── received/                        # Принятые вылеты (<run_id>/) и живая сессия (live_session/)
│
├── ground_station/                      # Наземная / облачная станция ИИ, картографии и Web UI
│   ├── gui/
│   │   ├── server.py       (786 строк)  # Многопоточный HTTP/REST + MJPEG сервер (:8080, --sim, --relay-to)
│   │   ├── live_bridge.py (1975 строк)  # Ядро: Wi-Fi скан, SSH-деплой агента, 2 камеры, async YOLO26,
│   │   │                                # 3D-проекция на карту со Spatial NMS 0.28м, приём/отправка Relay
│   │   ├── ui_template.py (4285 строк)  # SPA-интерфейс 2026 Mission Control (4 вкладки, Tektur/Montserrat,
│   │   │                                # Split/PiP 2 камеры, SVG-конус подвеса, 2D-радар клетки, студия ИИ)
│   │   ├── uplink_relay.py (652 строки) # Полевой ретранслятор Mac -> Облако (2 камеры + телеметрия + Wi-Fi Mac)
│   │   └── sim_engine.py   (468 строк)  # Физический и 3D-визуальный симулятор Пионер Мини 2 (MAIN + OPT)
│   │
│   ├── mapping/
│   │   └── mapper.py       (213 строк)  # Pinhole + undistort 3D-проекция луча на пол, GSD, Spatial NMS, GeoJSON
│   ├── vision/
│   │   ├── detect_mosaic.py(450 строк)  # Тайловый прогон YOLO26 по mosaic.jpg / кадрам -> кропы + карты
│   │   ├── detector_yolo26.py(142 стр.) # Обёртка инференса, дообучения (fine-tune) и экспорта YOLO26
│   │   └── dataset_builder.py (78 стр.) # Нарезка резких уникальных кадров из видео дрона для датасета
│   └── calibration/
│       └── camera_calib.py (203 строки) # Калибровка любой камеры по шахматной доске -> camera_profile.json
│
├── deploy/
│   ├── deploy_tailscale.py(1193 строки) # Автодеплой по SSH на Linux-сервер (CUDA/OpenVINO, systemd, туннели)
│   └── README_DEPLOY.md                 # Инструкция по эксплуатации облачного сервера и ретранслятора
│
├── tests/
│   ├── test_drone_agent_math.py (542)   # 14 тестов FLU-математики, геофенсинга, серво и мягкой посадки
│   ├── test_v3_platform.py      (453)   # 8 интеграционных тестов CameraModel, симулятора и UplinkRelay
│   ├── flight_accuracy_test.py  (158)   # Расчёт Loop Closure Error и RMSE по telemetry.csv и ground_truth.json
│   └── test.py                   (19)   # Тест квантованной YOLO26x INT8 OpenVINO на Intel NPU
│
└── docs/
    ├── PROJECT_HANDOFF_FULL.md / .txt / .pdf  # Этот сводный документ
    ├── API_AND_DATA_SCHEMAS.json              # Машиночитаемые схемы всех REST API и JSON-файлов
    ├── presentation_tsundere.pptx             # Презентация предзащиты (8 слайдов, Tektur/Montserrat)
    ├── выступление_цундере.md / .pdf / .txt   # Текст 5-минутной защиты по слайдам
    ├── ARCHITECTURE.md                        # Первичная архитектурная записка
    └── TEAM_GUIDE.md / CHECKLIST.md           # Операционные гайды для команды
```

---

## 5. Математика картографирования, сшивки и ИИ-обработки

### 5.1. Прямая 3D-проекция пикселя в метры комнаты (`ground_station/mapping/mapper.py`)
- Для каждой камеры создаётся независимая модель `CameraModel`:
  - **`MAIN` (`1080×720`, `fov_h_deg = 70.0°`, переменный `gimbal_deg ∈ [-80°, +30°]`):**
    - Угол наклона оптической оси вниз от горизонта: $p = \text{radians}(\text{clamp}(10^\circ - \text{gimbal\_deg}, -45^\circ, 90^\circ))$.
    - При косом взгляде (`gimbal_deg > -45°`) берётся **нижний центр** рамки объекта $(u, v) = ((x_1+x_2)/2, y_2)$ (точка контакта объекта с полом), а при крутом взгляде вниз (`≤ -45°`) — геометрический центр рамки.
  - **`OPT` (`1280×800`, `fov_h_deg = 84.0°`, фиксированный `gimbal_deg = -90.0°` → $p = 90^\circ$):**
    - Не зависит от текущего положения сервопривода `MAIN`!
- Нормализованный луч $(a, b) = ((u - c_x)/f_x, (v - c_y)/f_y)$ (с опциональной коррекцией дисторсии `cv2.undistortPoints`) пересекается с плоскостью пола на высоте $h$ (`dist_m` лазерного ToF):
  $$\text{denom} = b \cos p + \sin p$$
  - Если $\text{denom} \le 0.06$ (луч выше горизонта или скользит вдоль горизонта) либо наклонная дальность $> 6.0\text{ м}$ — точка **отбрасывается** (`None`), чтобы объекты на стенах/сетке не проецировались в ложные координаты пола.
  - Смещения по полу относительно дрона:
    $$\text{fwd\_offset} = \frac{h}{\text{denom}}(\cos p - b \sin p), \qquad \text{right\_offset} = \frac{h}{\text{denom}} \cdot a$$
  - Координаты объекта на 2D-радаре клетки (ориентированном по носу дрона при старте):
    $$X_{\text{map}} = \text{right}_{\text{drone}} + \text{right\_offset}, \qquad Y_{\text{map}} = \text{fwd}_{\text{drone}} + \text{fwd\_offset}$$

### 5.2. Пространственная дедупликация (`Spatial NMS`)
- Один и тот же предмет мусора попадает в десятки кадров во время полёта и на перекрывающихся снимках зон.
- И в живом полёте (`live_bridge.py`, радиус **`0.28 м`**), и при постобработке вылета (`mapper.py` / `detect_mosaic.py`, радиус **`0.25 м`**) детекции одного класса в пределах радиуса сливаются в **один физический объект** со средневзвешенными координатами, счётчиком подтверждений `observations` и сохранением лучшего по резкости/центровке кропа-иконки `crops/live_XXX.jpg` (`crops/item_XXX.jpg`).

### 5.3. Сшивка ортофотоплана (`pioneer_kit/stitch.py`)
- Извлекает признаки **SIFT** (`cv2.SIFT_create(2500)`), сопоставляет кадры с опорным центральным снимком `frame_001.jpg` (тест Лоу `0.72`) и оценивает гомографию `cv2.findHomography(..., cv2.RANSAC, 3.0)` (минимум `14` инлайеров, проверка выпуклости четырёхугольника, отношения площадей `0.25..4.0` и медианной ошибки репроекции `< 2.0 px`).
- Выполняет мягкое смешивание швов (`cv2.distanceTransform` feather-blending) и сохраняет **`mosaic.jpg`** + метаданные трансформации **`mosaic.json`** (`offset_px`, `frame_size_px`, `mosaic_size_px`, `reference_target_room_m`).
- В веб-сервере `POST /api/stitch` также реализован Python-фоллбэк, позволяющий сшивать даже неполные или ручные серии кадров `frame_*.jpg`.

---

## 6. Контракт API (Борт `:8866` и Сервер `:8080`)

Подробные JSON-схемы всех запросов и ответов вынесены в соседний файл **`docs/API_AND_DATA_SCHEMAS.json`**. Краткий перечень эндпоинтов:

### 6.1. Бортовой агент (`http://10.42.0.1:8866`, `pioneer_kit/drone_agent.py`)
- `GET /status` — полная телеметрия (`fly_state`, `battery_v`, `battery_temp_c`, `nav_system`, `nav_status`, `position`, `rel_position`, `nose_position`, `orientation`, `velocity`, `dist_m`, `gimbal_deg`, `servo_ok`, `servo_holds`, `servo_int_fix`, `camera_ok`, `camera_fps`, `opt_camera_ok`, `opt_camera_fps`, `mission_stage`, `logs`).
- `GET /snapshot/main.jpg` (алиас `/snapshot.jpg`) и `GET /snapshot/opt.jpg` — мгновенные JPEG-кадры обеих камер.
- `GET /stream/main.mjpeg` и `GET /stream/opt.mjpeg` — прямые MJPEG-потоки с борта.
- `GET /runs` и `GET /runs/<run_id>/<file>` — список и скачивание отснятых миссий из `~/workspace/pioneer_kit/outbox/` (автоматически синхронизируются в `pioneer_kit/received/` после посадки).
- `POST /gimbal` `{"angle": -80..30}` и `POST /gimbal/sweep` `{}` — установка угла сервоподвеса (`int`) и наземный тестовый прогон `[+10°, -45°, -80°]`.
- `POST /flight/takeoff` `{"altitude_m": 1.2}` и `POST /flight/nudge` `{"fwd_m", "right_m", "up_m", "yaw_deg"}` — ручной взлёт в зависание (с watchdog автопосадки через 75 с бездействия) и шаги по `±0.25 м` относительно носа.
- `POST /mission/start` `{"zones": [{"name", "fwd", "right"}], "altitude_m", "hover_s", "gimbal_deg"}` — автономный облёт выбранных зон клетки с сохранением `frame_XXX.jpg` + `opt_XXX.jpg` и автовозвратом в центр.
- `POST /mission/stop` и `POST /land` — немедленная отмена маршрута и двухступенчатая мягкая посадка `_soft_land()`.

### 6.2. Веб-сервер и облачный узел (`:8080`, `ground_station/gui/server.py`)
- **UI & Потоки:** `GET /`, `GET /stream/main` (`/stream/video`), `GET /stream/opt`, `GET /files/<run>/<file>`.
- **Состояние & Wi-Fi (с прозрачным пробросом на полевой Mac через Relay):** `GET /api/live/state`, `GET /api/wifi/current`, `GET /api/wifi/scan[?force=1]`, `POST /api/wifi/connect`, `POST /api/drone/connect`.
- **Управление БПЛА (единый роутинг Sim / Relay / Direct):** `POST /api/drone/gimbal`, `/api/drone/gimbal/sweep`, `/api/drone/led`, `/api/drone/flight/takeoff`, `/api/drone/flight/nudge`, `/api/drone/mission/start`, `/api/drone/mission/stop`.
- **ИИ YOLO26 & Живая карта:** `POST /api/vision/config` (`enabled`, `target: main|opt|both`, `weights`, `device`, `conf`, `trash_only`, `auto_pin`), `POST /api/vision/pin`, `POST /api/vision/clear`, `GET /api/vision/export.geojson`, `GET /api/vision/export.csv`.
- **Облачный релей & 3D-симулятор:** `POST /api/relay/push` (приём пакетов от `UplinkRelayClient`), `POST /api/relay/client`, `POST /api/sim/toggle`.
- **Архив, сшивка, калибровка и датасет:** `GET /api/runs`, `GET /api/runs/<run>`, `POST /api/stitch`, `POST /api/detect`, `POST /api/calibration/gsd`, `POST /api/studio/extract`.

---

## 7. Развёртывание и команды запуска

### 7.1. Полевой MacBook (рядом с клеткой и дроном)
```bash
cd "/Users/kirillkulikov/Downloads/геоскан"
# Запуск локального сервиса + автоматический мост на облачный GPU-сервер в Tailscale:
./.venv/bin/python -u ground_station/gui/server.py \
  --host 0.0.0.0 --port 8080 \
  --relay-to http://miwifi-rd04-srv.tail9832cb.ts.net:8080
```
*(Mac одновременно держит интернет/Tailscale через USB-модем телефона `en7` и подключается по Wi-Fi `en0` к дрону `10.42.0.1`.)*

### 7.2. Облачный GPU-сервер (`miwifi-rd04-srv.tail9832cb.ts.net`, Fedora 43 + RTX 2060)
- Установлен в `/opt/tech-tsundere` (симлинк `~/tech-tsundere`), виртуальное окружение `/opt/tech-tsundere/.venv` (`Python 3.12` + `torch cu124` + `ultralytics` + `opencv-python-headless`).
- Управляется `systemd`:
  ```bash
  sudo systemctl status tech-tsundere.service
  sudo systemctl status tech-tsundere-tunnel.service
  cat /opt/tech-tsundere/public_url.txt
  ```
- Повторная выкатка обновлений с Mac на сервер:
  ```bash
  rsync -az --exclude '.venv/' --exclude '.git/' --exclude '*.pt' --exclude 'pioneer_kit/received/' \
    "/Users/kirillkulikov/Downloads/геоскан/" <SSH_USER>@miwifi-rd04-srv.tail9832cb.ts.net:/opt/tech-tsundere/
  ssh <SSH_USER>@miwifi-rd04-srv.tail9832cb.ts.net "sudo systemctl restart tech-tsundere.service"
  ```

### 7.3. Запуск автотестов (22 теста)
```bash
./.venv/bin/python -m unittest tests/test_drone_agent_math.py tests/test_v3_platform.py
```

---

## 8. Рекомендуемые направления доработки (ТЗ для следующей нейросети)

Если передаёте проект другой нейросети на дальнейшее развитие, вот самые сильные точки роста, которые **не нарушат** отлаженную полётную механику:

1. **Дообучение (Fine-Tuning) кастомной модели `YOLO26x` / `YOLO26n` именно под мусор с камер `OV13B10` и `OV9281`:**
   - Сейчас используются базовые веса COCO (`yolo26x.pt`, `yolo26n.pt`), где пластиковые бутылки/стаканы ловятся хорошо (`bottle`, `cup`), но смятая бумага, жестяные банки и обёртки иногда классифицируются общими классами или пропускаются на монохромной камере `OPT`.
   - Можно добавить прямо во Вкладку 4 (`Калибровка · Датасет ИИ`) браузерную мини-разметку (рисование рамок мышкой на кадрах из `datasets/raw_frames/` с сохранением YOLO `.txt` лейблов по классам `plastic_bottle`, `aluminum_can`, `paper_cup`, `wrapper`, `cardboard`) и кнопку запуска `detector_yolo26.py` fine-tune прямо на GPU **RTX 2060** облачного сервера с живым графиком `loss / mAP50`!
2. **WebSocket / WebRTC транспорт вместо JSON-base64 поллинга в `uplink_relay.py`:**
   - Сейчас `uplink_relay.py` шлёт сжатые `640px` JPEG в base64 по HTTP POST (`~35–45 КБ` за тик), что через LTE-модем телефона даёт ~1–4 FPS при слабой сотовой связи и ~10 FPS при хорошей. Перевод канала `Mac <-> miwifi-rd04-srv` на бинарный постоянный сокет (или multipart HTTP keep-alive поток без base64 оверхеда +33%) поднимет частоту кадров в облаке в 1.5–2 раза при том же LTE-канале.
3. **Автоматический пайплайн после посадки («Приземлился → Автосшивка `mosaic.jpg` → Автоотчёт PDF»):**
   - Сейчас `_outbox_sync_loop` в `live_bridge.py` автоматически скачивает `frame_*.jpg` и `opt_*.jpg` с борта после завершения миссии. Можно автоматически вызывать после скачивания `stitch_run_directory()` + `detect_mosaic.py` на GPU `RTX 2060` и генерировать готовый PDF-протокол осмотра площадки (с ортофотопланом, таблицей координат мусора, кропами и расчётом погрешности `flight_accuracy_test.py`).
4. **Калибровка угла поворота нижней камеры `OPT` (`opt_mount_offset_deg`) и дисторсии `OV9281`:**
   - Добавить в настройки `CameraModel` точный угол ориентации матрицы `OV9281` относительно оси носа `+FWD` (проверяется одним снимком `opt_001.jpg` над стрелкой на полу), чтобы координаты при пине с нижней камеры `OPT` совпадали с `MAIN` до сантиметра.
5. **Постоянный публичный домен Tailscale Funnel (`https://miwifi-rd04-srv.tail9832cb.ts.net`):**
   - Как только в админке Tailnet будет включён переключатель Funnel ACL, достаточно выполнить на сервере `sudo tailscale funnel --bg 8080`, чтобы заменить бесплатный `localhost.run` туннель на постоянный безлимитный HTTPS-домен Tailscale.
