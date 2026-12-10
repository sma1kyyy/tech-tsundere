"""Ручной локальный прогон OpenVINO на видео (требуется подготовленная модель)."""


if __name__ == "__main__":
    from ultralytics import YOLO


    model = YOLO("yolo26x_int8_openvino_model", task="detect")  # лёгкая базовая модель; для видеопотока часто берут .track()
    for r in model.predict(source="C:\\Users\\Sirius\\Desktop\\AItest\\VID_20261209_101450.mp4", stream=True, verbose=False, show=True, device="intel:npu",):
        items = []
        for box in r.boxes:
            cls_id = int(box.cls[0])
            items.append({
                "label": r.names[cls_id],
                "conf": round(float(box.conf[0]), 2),
                "xyxy": [round(v, 1) for v in box.xyxy[0].tolist()],
            })

        if items:
            print(items)
        ms = r.speed["preprocess"] + r.speed["inference"] + r.speed["postprocess"]
        print(f"{ms:.1f} ms ({1000 / max(ms, 1e-6):.1f} max FPS)")

