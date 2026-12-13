/**
 * Lightweight browser-side MediaPipe FaceLandmarker analyzer.
 * Loaded lazily inside the Exam Room only so non-student consoles remain fast.
 */
import { FilesetResolver, FaceLandmarker } from '@mediapipe/tasks-vision';

export interface BrowserVisionSignal {
  type: 'no_face' | 'multi_face' | 'head_turn';
  detail: string;
}

export class BrowserMediaPipeMonitor {
  private landmarker: FaceLandmarker | null = null;
  private initFailed = false;
  private streak = { no_face: 0, multi_face: 0, head_turn: 0 };

  async init(): Promise<boolean> {
    if (this.landmarker) return true;
    if (this.initFailed) return false;
    try {
      const vision = await FilesetResolver.forVisionTasks(
        'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.22-rc.20250304/wasm'
      );
      this.landmarker = await FaceLandmarker.createFromOptions(vision, {
        baseOptions: {
          modelAssetPath:
            'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
          delegate: 'CPU',
        },
        outputFaceBlendshapes: false,
        runningMode: 'VIDEO',
        numFaces: 3,
      });
      return true;
    } catch {
      this.initFailed = true;
      return false;
    }
  }

  analyzeVideoFrame(video: HTMLVideoElement, timestampMs: number): BrowserVisionSignal | null {
    if (!this.landmarker || video.readyState < 2 || !video.videoWidth) return null;
    try {
      const res = this.landmarker.detectForVideo(video, timestampMs);
      const count = res.faceLandmarks?.length || 0;

      if (count === 0) {
        this.streak.no_face += 1;
        this.streak.multi_face = 0;
        this.streak.head_turn = 0;
        if (this.streak.no_face >= 2) {
          this.streak.no_face = 0;
          return { type: 'no_face', detail: 'Browser MediaPipe AI detected candidate absent from frame.' };
        }
        return null;
      }

      if (count > 1) {
        this.streak.multi_face += 1;
        this.streak.no_face = 0;
        if (this.streak.multi_face >= 2) {
          this.streak.multi_face = 0;
          return { type: 'multi_face', detail: `Browser MediaPipe AI detected ${count} faces in frame.` };
        }
        return null;
      }

      this.streak.no_face = 0;
      this.streak.multi_face = 0;

      // Estimate extreme horizontal head yaw using nose tip (#1) vs outer cheeks (#234, #454)
      const lm = res.faceLandmarks[0];
      if (lm && lm[1] && lm[234] && lm[454]) {
        const leftSpan = Math.abs(lm[1].x - lm[234].x);
        const rightSpan = Math.abs(lm[454].x - lm[1].x);
        const ratio = Math.min(leftSpan, rightSpan) / Math.max(leftSpan, rightSpan, 0.001);
        if (ratio < 0.28) {
          this.streak.head_turn += 1;
          if (this.streak.head_turn >= 2) {
            this.streak.head_turn = 0;
            return { type: 'head_turn', detail: 'Browser MediaPipe AI detected sustained off-screen head turn.' };
          }
        } else {
          this.streak.head_turn = 0;
        }
      }
    } catch {
      // ignore transient frame read error
    }
    return null;
  }

  dispose(): void {
    try {
      this.landmarker?.close();
    } catch {
      // ignore
    }
    this.landmarker = null;
  }
}
