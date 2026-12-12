import numpy as np
from ultralytics import YOLO
from backend.app.config import config

class PhoneDetector:
    def __init__(self, conf: float = config.phone_conf):
        self.conf = conf
        self.model = YOLO("yolov8n.pt")

    def detect(self, image_bgr: np.ndarray) -> bool:
        results = self.model(image_bgr, conf=self.conf, classes=[67], verbose=False)
        if len(results) > 0 and len(results[0].boxes) > 0:
            return True
        return False
