import cv2
from backend.app.detectors.face import FaceDetector
from backend.app.detectors.pose import matrix_to_euler_angles
from backend.app.detectors.gaze import compute_gaze_ratio
from backend.app.detectors.phone import PhoneDetector
from backend.app.config import config

def main():
    face_det = FaceDetector()
    phone_det = PhoneDetector()

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Could not open webcam")
        return

    frame_count = 0
    phone_detected = False

    print("Starting ProctorLite Detector Test... Press 'q' to quit.")

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_count += 1
        h, w, _ = frame.shape

        face_count, landmarks, matrix = face_det.detect(frame)
        yaw, pitch, roll = (0.0, 0.0, 0.0)
        gaze_h = None

        if face_count > 0:
            yaw, pitch, roll = matrix_to_euler_angles(matrix)
            gaze_h, _ = compute_gaze_ratio(landmarks, w, h)

        if frame_count % config.phone_every_n_frames == 0:
            phone_detected = phone_det.detect(frame)

        cv2.putText(frame, f"Faces: {face_count}", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        cv2.putText(frame, f"Yaw: {yaw:.1f} Pitch: {pitch:.1f}", (20, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        gaze_str = f"{gaze_h:.2f}" if gaze_h is not None else "N/A"
        cv2.putText(frame, f"Gaze H: {gaze_str}", (20, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        cv2.putText(frame, f"Phone: {'YES' if phone_detected else 'NO'}", (20, 160), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255) if phone_detected else (0, 255, 0), 2)

        cv2.imshow("ProctorLite Detector Test", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
