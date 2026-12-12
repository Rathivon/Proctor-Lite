import os
import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

class FaceDetector:
    def __init__(self, model_path: str = "models/face_landmarker.task"):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"Face landmarker model not found at {model_path}")
        
        base_options = python.BaseOptions(model_asset_path=model_path)
        options = vision.FaceLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.IMAGE,
            num_faces=4,
            output_facial_transformation_matrixes=True
        )
        self.landmarker = vision.FaceLandmarker.create_from_options(options)

    def detect(self, image_bgr: np.ndarray):
        rgb_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_image)
        result = self.landmarker.detect(mp_image)

        face_count = len(result.face_landmarks) if result.face_landmarks else 0
        landmarks = result.face_landmarks[0] if face_count > 0 else None
        
        matrix = None
        if result.facial_transformation_matrixes and len(result.facial_transformation_matrixes) > 0:
            matrix = result.facial_transformation_matrixes[0]
            
        return face_count, landmarks, matrix


