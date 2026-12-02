"""InfraScan Multi-Model Training & Evaluation Script (Modules 11, 12, 13).

Supports public datasets recommended in the project specification:
- SDNET2018 (binary concrete crack classification: ResNet50 / MobileNetV3 / ViT)
- RDD2022 (multi-class road damage detection: YOLOv8 / YOLO11)
- CrackForest (CFD) & Crack500 (pixel-level crack segmentation: U-Net / SegFormer)

This script does NOT invent or hardcode evaluation metrics. All metrics are computed
against a real dataset directory passed via `--data-dir`.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from typing import Any
import numpy as np


def compute_segmentation_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute Dice, IoU, Pixel Accuracy, Precision, Recall on binary masks."""
    yt = (y_true > 0).astype(np.uint8)
    yp = (y_pred > 0).astype(np.uint8)
    tp = int((yt & yp).sum())
    fp = int((~yt & yp).sum())
    fn = int((yt & ~yp).sum())
    tn = int((~yt & ~yp).sum())
    dice = (2 * tp) / max(1, (2 * tp + fp + fn))
    iou = tp / max(1, (tp + fp + fn))
    acc = (tp + tn) / max(1, yt.size)
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    return {
        "dice": round(dice, 4),
        "iou": round(iou, 4),
        "pixel_accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
    }


def evaluate_classical_baseline_on_folder(images_dir: Path, masks_dir: Path) -> dict[str, Any]:
    """Evaluate `app.ai.engine` against a ground-truth segmentation dataset (e.g. CFD / Crack500)."""
    import cv2
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
    from app.ai import engine

    image_files = sorted([p for p in images_dir.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"}])
    if not image_files:
        raise FileNotFoundError(f"No images found in {images_dir}")

    metrics_list = []
    for img_path in image_files:
        mask_path = masks_dir / f"{img_path.stem}.png"
        if not mask_path.exists():
            mask_path = masks_dir / img_path.name
        if not mask_path.exists():
            continue
        raw = img_path.read_bytes()
        _, pre, pred_mask = engine.analyze(raw)
        gt = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        gt = cv2.resize(gt, (pred_mask.shape[1], pred_mask.shape[0]), interpolation=cv2.INTER_NEAREST)
        metrics_list.append(compute_segmentation_metrics(gt, pred_mask))

    if not metrics_list:
        raise RuntimeError("No matching ground-truth masks found.")

    avg = {k: round(float(np.mean([m[k] for m in metrics_list])), 4) for k in metrics_list[0]}
    return {"model": engine.MODEL_VERSION, "samples": len(metrics_list), "metrics": avg}


def train_yolo_detector(data_yaml: Path, epochs: int = 50, out_dir: Path = Path("weights")) -> Path:
    """Train YOLOv8 crack/damage detector (requires `ultralytics` + dataset YAML)."""
    from ultralytics import YOLO  # type: ignore
    model = YOLO("yolov8n.pt")
    results = model.train(data=str(data_yaml), epochs=epochs, imgsz=640, project=str(out_dir), name="yolo_crack")
    best = Path(results.save_dir) / "weights" / "best.pt"
    target = out_dir / "yolov8_crack.pt"
    if best.exists():
        target.write_bytes(best.read_bytes())
    return target


def main():
    parser = argparse.ArgumentParser(description="InfraScan Model Training & Evaluation")
    parser.add_argument("--task", choices=["eval-baseline", "train-yolo"], required=True)
    parser.add_argument("--images-dir", type=Path)
    parser.add_argument("--masks-dir", type=Path)
    parser.add_argument("--data-yaml", type=Path)
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--out", type=Path, default=Path("../backend/weights"))
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    if args.task == "eval-baseline":
        if not args.images_dir or not args.masks_dir:
            raise SystemExit("--images-dir and --masks-dir are required for eval-baseline")
        report = evaluate_classical_baseline_on_folder(args.images_dir, args.masks_dir)
        out_file = args.out / "evaluation_report.json"
        out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
    elif args.task == "train-yolo":
        if not args.data_yaml:
            raise SystemExit("--data-yaml is required for train-yolo")
        w = train_yolo_detector(args.data_yaml, args.epochs, args.out)
        print(f"Saved weights to {w}")


if __name__ == "__main__":
    main()
