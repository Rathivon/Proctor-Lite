import numpy as np

def compute_gaze_ratio(landmarks, width: int = 640, height: int = 480):
    """
    Computes horizontal gaze ratio (0.0 to 1.0) averaged across both eyes.
    """
    if not landmarks:
        return None, None

    def get_pt(idx):
        lm = landmarks[idx]
        return np.array([lm.x * width, lm.y * height])

    # Left eye: corners 33, 133; iris 468
    l_corner1 = get_pt(33)
    l_corner2 = get_pt(133)
    l_iris = get_pt(468)

    # Right eye: corners 362, 263; iris 473
    r_corner1 = get_pt(362)
    r_corner2 = get_pt(263)
    r_iris = get_pt(473)

    def calc_ratio(c1, c2, iris):
        total_dist = np.linalg.norm(c2 - c1)
        if total_dist == 0:
            return 0.5
        iris_dist = np.linalg.norm(iris - c1)
        return iris_dist / total_dist

    l_ratio = calc_ratio(l_corner1, l_corner2, l_iris)
    r_ratio = calc_ratio(r_corner1, r_corner2, r_iris)

    gaze_h = (l_ratio + r_ratio) / 2.0
    return float(gaze_h), 0.5
