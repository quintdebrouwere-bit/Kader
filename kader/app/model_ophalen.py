"""Haalt YuNet op bij OpenCV en probeert het meteen uit. Mislukt dit, dan snijdt de app bij zonder gezichten te zoeken."""
import urllib.request
from pathlib import Path
URL = "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
p = Path(__file__).parent / "model" / "yunet.onnx"
try:
    p.parent.mkdir(exist_ok=True)
    p.write_bytes(urllib.request.urlopen(URL, timeout=60).read(5_000_000))
    import cv2, numpy as np
    cv2.FaceDetectorYN.create(str(p), "", (320, 320)).detect(np.zeros((320, 320, 3), np.uint8))
    print("gezichtsherkenning klaar")
except Exception as e:
    p.unlink(missing_ok=True); print("geen gezichtsherkenning:", e)
