import math
import numpy as np

def matrix_to_euler_angles(matrix: np.ndarray):
    """
    Extracts Yaw, Pitch, Roll in degrees from 4x4 transformation matrix.
    Returns (yaw, pitch, roll).
    """
    if matrix is None:
        return 0.0, 0.0, 0.0

    R = matrix[:3, :3]
    
    sy = math.sqrt(R[0, 0] * R[0, 0] + R[1, 0] * R[1, 0])
    singular = sy < 1e-6

    if not singular:
        pitch = math.atan2(R[2, 1], R[2, 2])
        yaw = math.atan2(-R[2, 0], sy)
        roll = math.atan2(R[1, 0], R[0, 0])
    else:
        pitch = math.atan2(-R[1, 2], R[1, 1])
        yaw = math.atan2(-R[2, 0], sy)
        roll = 0.0

    return math.degrees(yaw), math.degrees(pitch), math.degrees(roll)
