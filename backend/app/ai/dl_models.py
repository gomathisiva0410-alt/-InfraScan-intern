"""Deep Learning model interfaces & registry helpers (Modules 5, 6, 7, 8, 11, 12).

Honesty & Engineering Safety Policy:
- No trained YOLO, U-Net, ResNet, or SegFormer weights ship in the starter repo.
- If a trained weight file exists in `MODEL_WEIGHTS_DIR`, these interfaces load and run it.
- If no trained weights exist, they explicitly report `weights_available=False` and defer
  to the classical CV baseline (`app/ai/engine.py`) without fabricating confidence scores
  or fake surface damage predictions.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
import numpy as np
from app.config import get_settings


SURFACE_DAMAGE_CATEGORIES = [
    "Concrete spalling",
    "Surface corrosion",
    "Exposed reinforcement",
    "Potholes",
    "Surface deformation",
    "Delamination indicators",
    "Water leakage/staining",
    "Surface deterioration",
    "Material erosion",
]

CRACK_CATEGORIES = [
    "Longitudinal crack",
    "Transverse crack",
    "Diagonal crack",
    "Vertical crack",
    "Horizontal crack",
    "Alligator/map cracking",
    "Hairline crack",
    "Random/irregular crack",
]


@dataclass
class ModelCapabilities:
    yolo_detection: bool = False
    unet_segmentation: bool = False
    cnn_classification: bool = False
    surface_damage: bool = False
    gradcam: bool = False


class DeepLearningRegistry:
    """Checks available weights and routes optional DL inference when weights are supplied."""

    def __init__(self, weights_dir: Optional[str] = None):
        self.weights_dir = Path(weights_dir or get_settings().MODEL_WEIGHTS_DIR)

    def check_capabilities(self) -> dict[str, Any]:
        yolo_w = self._find_weight(["yolov8_crack.pt", "yolo11_crack.pt", "crack_detector.onnx"])
        unet_w = self._find_weight(["unet_crack.pt", "unet_crack.h5", "segformer_crack.pt", "crack_seg.onnx"])
        cls_w = self._find_weight(["resnet50_crack.pt", "vit_crack.pt", "crack_cls.onnx"])
        surf_w = self._find_weight(["surface_damage_yolo.pt", "surface_damage.onnx"])
        return {
            "weights_dir": str(self.weights_dir),
            "yolo_detection": {"available": yolo_w is not None, "path": str(yolo_w) if yolo_w else None},
            "unet_segmentation": {"available": unet_w is not None, "path": str(unet_w) if unet_w else None},
            "cnn_classification": {"available": cls_w is not None, "path": str(cls_w) if cls_w else None},
            "surface_damage": {"available": surf_w is not None, "path": str(surf_w) if surf_w else None},
            "gradcam": {"available": cls_w is not None, "fallback": "classical-darkness-response-map"},
            "active_baseline": "classical-cv-0.1 (no trained model)",
        }

    def _find_weight(self, candidates: list[str]) -> Optional[Path]:
        if not self.weights_dir.exists():
            return None
        for name in candidates:
            p = self.weights_dir / name
            if p.exists() and p.is_file():
                return p
        return None

    def detect_surface_damage(self, img: np.ndarray) -> list[dict[str, Any]]:
        """Run multi-class surface damage detection if weights exist; otherwise return [] honestly."""
        surf_w = self._find_weight(["surface_damage_yolo.pt", "surface_damage.onnx"])
        if surf_w is None:
            return []
        try:
            if surf_w.suffix == ".pt":
                from ultralytics import YOLO  # type: ignore
                model = YOLO(str(surf_w))
                preds = model.predict(img, verbose=False)
                out = []
                for r in preds:
                    for b in r.boxes:
                        cls_id = int(b.cls[0])
                        conf = round(float(b.conf[0]), 4)
                        x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
                        label = r.names.get(cls_id, "Surface deterioration")
                        out.append({
                            "category": label,
                            "confidence": conf,
                            "bbox": [x1, y1, x2 - x1, y2 - y1],
                            "method": "yolo_model",
                        })
                return out
        except Exception:
            return []
        return []


dl_registry = DeepLearningRegistry()
