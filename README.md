# Обнаружение и картографирование мусора — Команда «Цундере»

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/UAV-Geoscan%20Pioneer%20Mini%202-blue.svg)](#)
[![SDK](https://img.shields.io/badge/SDK-pioneer__sdk2%200.16.1-informational.svg)](#)
[![Model](https://img.shields.io/badge/AI-Ultralytics%20YOLO26x-orange.svg)](#)
[![Event](https://img.shields.io/badge/Технологический%20суверенитет-2026-red.svg)](#)

**Автономная Open-Source система обнаружения и картографирования мусора на базе БПЛА «Геоскан Пионер Мини 2» и нейросети YOLO26x.**

> **Технологический суверенитет 2026** · Направление: **Беспилотные технологии** · Команда **«Цундере»**

---

## Постановка кейса и условия среды

- **Платформа:** «Геоскан Пионер Мини 2» (8-ядерный Rockchip RK3576, 4 ГБ ОЗУ, NPU 6 TOPS, PioneerOS Ubuntu 24.04 ARM64, `pioneer_sdk2 0.16.1`, камера 13 Мп `OV13B10` на сервоподвесе `−80°` с `ServoPriority.HIGH`, оптический поток `OV9281`, лазерный ToF-дальномер `VI5300` до 4 м, 32 ГБ eMMC).
- **Площадка:** закрытая клетка **3.0 × 3.0 × 3.0 м** без GPS, максимальный набор высоты **≤ 2.5 м** (рабочая высота облёта **2.0 м**, защита по потолку **2.20 м**, горизонтальный геофенсинг `|X|, |Y| ≤ 1.01 м`).
- **Нейросеть:** **Ultralytics `YOLO26x`** (**55.7M параметров**, **193.9 GFLOPs**, **57.5 mAP50-95**, NMS-free, без DFL, механизм `STAL` для мелкого мусора; совместимость с лёгким edge-профилем `YOLO26n` под бортовой NPU).
- **Данные:** готового датасета нет — съёмка ведётся напрямую с дрона на площадке с последующей нарезкой резких кадров и дообучением.

---

## Что уже реализовано в коде

1. **Защищённый бортовой контур (`pioneer_kit/board.py`, `route.py`, `start.py`):**
   - Валидатор маршрута под клетку 3×3×3 м (`room.test.json` — квадрат 1.5×1.5 м, 5 точек; `room.json` — адаптивная сетка `auto / five / nine` с перекрытием 50–85% и матрицей поворота осей комнаты в оси SDK).
   - Жёсткий геофенсинг (`|X|, |Y|, Z`), контроль стабилизации в точке (`tolerance = 0.10 м`, скорость `≤ 0.12 м/с`, рысканье `≤ 8°`), подписка на аварийные события АКБ/удара (`LOW_VOLTAGE1/2`, `LOW_CHARGE`, `SHOCK`), штатная посадка по `Ctrl+C` с ожиданием `ON_LAND`.
   - Работа с камерой `OV13B10` в надир (`−80°`, `ServoPriority.HIGH`), сброс буфера перед снимком, автоматический фолбэк на локальный RTSP `rtsp://127.0.0.1:8554/<name>` и диагностика GStreamer.
   - Запись `telemetry.csv`, `run.json` и JPEG с **SHA-256** контрольной суммой.
2. **Автоматическая передача и сшивка карты (`pioneer_kit/transfer.py`, `stitch.py`):**
   - Бортовой HTTP-сервер (`http://10.42.0.1:8765/runs`) + клиент `transfer.py watch` на ноутбуке с проверкой целостности **SHA-256** каждого кадра и живым выводом телеметрии.
   - Автоматический запуск сшивки **`stitch.py`** (SIFT + RANSAC, проверка выпуклости/площади проекции, медианная ошибка `< 2.0 px`, feather-блендинг через `distanceTransform`) → готовая общая карта **`mosaic.jpg`**.
3. **Детекция `YOLO26x`, кропы-иконки, калибровка и GUI (`ground_station/`):**
   - `detect_mosaic.py` — прогон `YOLO26x` по `mosaic.jpg`, обрезка найденного мусора в иконки-кропы (`crops/item_XXX.jpg`), расчёт координат $(X, Y)$ в метрах и генерация `annotated_map.jpg` + `detections.json`.
   - `camera_calib.py` — Camera-Agnostic калибровка любой камеры по шахматной доске и расчёт GSD.
   - `dataset_builder.py` и `detector_yolo26.py` — нарезка резких кадров с видео дрона (фильтр Лапласиана) и дообучение `YOLO26x`.
   - `gui/server.py` + `gui/live_bridge.py` + `pioneer_kit/drone_agent.py` — единый веб-сервис управления БПЛА: сканирование Wi-Fi сетей дронов и прямое подключение из браузера, живая трансляция камеры `OV13B10` с наложением **Live YOLO26x / YOLO26n**, управление углом подвеса (`−80°..+30°`), выбор зон клетки 3×3 м, кнопки **СТАРТ / ЭКСТРЕННЫЙ СТОП (`Esc`)** и архив карт.

---

## Структура репозитория

```text
tech-tsundere/
├── pioneer_kit/                   # Боевой комплект для борта Пионер Мини 2 и ноутбука
│   ├── drone_agent.py             # Бортовой HTTP-агент (:8866): RTSP-камера, подвес, полёт по зонам, СТОП
│   ├── start.py                   # Точка входа на борту: serve | camera | plan | fly
│   ├── board.py                   # Защищённый полёт, геофенсинг, камера -80°, RTSP-фолбэк, запись
│   ├── route.py                   # Планировщик и валидатор маршрута под клетку 3×3×3 м
│   ├── transfer.py                # HTTP-раздача (борт) и приём с SHA-256 + автосшивка (ПК)
│   ├── stitch.py                  # SIFT + RANSAC + feather-блендинг -> mosaic.jpg
│   ├── room.test.json             # Конфиг тестового квадрата 1.5×1.5 м на высоте 2.0 м
│   └── room.json                  # Конфиг полного облёта площадки
├── ground_station/                # ИИ-обработка, калибровка и GUI на ПК
│   ├── calibration/
│   │   └── camera_calib.py        # Калибровка разных камер по шахматной доске + расчёт GSD
│   ├── mapping/
│   │   └── mapper.py              # Проекция (u,v)->(X,Y), Spatial NMS дедупликация, GeoJSON
│   ├── vision/
│   │   ├── detect_mosaic.py       # YOLO26x по mosaic.jpg -> кропы-иконки + annotated_map.jpg
│   │   ├── detector_yolo26.py     # Инференс, дообучение и экспорт Ultralytics YOLO26x
│   │   └── dataset_builder.py     # Нарезка резких кадров с видео дрона (фильтр Лапласиана)
│   └── gui/
│       ├── server.py              # Веб-сервис управления (Wi-Fi подключение, Live камера + YOLO26, зоны, архив)
│       └── live_bridge.py         # Мост Wi-Fi сканер + автозапуск drone_agent.py + Live YOLO26 MJPEG-поток
├── tests/
│   └── flight_accuracy_test.py    # Расчёт погрешности полёта (Loop Closure Error & RMSE)
├── docs/
│   ├── presentation_tsundere.pptx # Готовая презентация предзащиты (8 слайдов, стиль Сириус)
│   ├── TEAM_GUIDE.md              # Полный пошаговый гайд для команды (от git clone до YOLO26x)
│   ├── CHECKLIST.md               # Краткий боевой чек-лист запуска на дроне и ноутбуке
│   ├── ARCHITECTURE.md            # Полная архитектура, ТТХ железа, сравнение с аналогами
│   └── PITCH_5MIN.md              # Сценарий 5-минутного выступления (под 8 слайдов) и Q&A
├── requirements.txt
└── LICENSE
```

---

## Быстрый старт

### 1. Проверка маршрута на земле (без дрона)
```bash
python3 pioneer_kit/start.py plan
```

### 2. Боевой запуск на дроне и ноутбуке
Подробная инструкция для всей команды: **[docs/TEAM_GUIDE.md](docs/TEAM_GUIDE.md)** (краткий чек-лист — [docs/CHECKLIST.md](docs/CHECKLIST.md)):
- На борту: `python3 -u start.py` (раздача) → `python3 -u start.py camera` → `python3 -u start.py fly --confirm-down`
- На ноутбуке (полный автомат: приём SHA-256 + сшивка `mosaic.jpg` + детекция `YOLO26x`):
  `python3 pioneer_kit/transfer.py watch --detect --weights yolo26x_int8_openvino_model --device intel:npu`
- Или ручной запуск детекции по вылету (`mosaic` / `frames` со Spatial NMS и 3D-проекцией подвеса `−80°`):
  `python3 ground_station/vision/detect_mosaic.py pioneer_kit/received/<запуск>`
- Расчёт реальной погрешности (Loop Closure + RMSE):
  `python3 tests/flight_accuracy_test.py pioneer_kit/received/<запуск> --truth ground_truth.json`

### 3. Веб-сервис управления дроном, камерой и Live YOLO26 (главный режим)
```bash
python3 ground_station/gui/server.py --port 8080
# Откройте в браузере: http://127.0.0.1:8080
```
- **Вкладка 1 (Подключение дрона):** автоматический скан Wi-Fi сетей дронов (`PMINI2-*`, `mini2-*`), подключение в один клик, автозагрузка и старт бортового агента `drone_agent.py` (`:8866`).
- **Вкладка 2 (Режим полёта):** живая трансляция камеры с детекциями **YOLO26x / YOLO26n**, переключение модели/порога `conf`, управление подвесом камеры (`−80°..+30°`), кликабельная сетка зон клетки 3×3 м, кнопки **▶ СТАРТ ПОЛЁТА ПО ЗОНАМ** и **⏹ СТОП / ПОСАДКА** (клавиша `Esc`).
- **Вкладка 3 (Архив вылетов):** просмотр сшитых карт `mosaic.jpg`, `annotated_map.jpg` и реестра находок.

## Лицензия
Проект распространяется под открытой лицензией [MIT](LICENSE).
