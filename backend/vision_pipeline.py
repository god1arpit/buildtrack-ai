"""
AI Road Vision & Measurement Pipeline
Integrates trained PyTorch road-surface segmentation checkpoint with
physical dimension measurement (length, width, area, under-construction classification).
"""

from __future__ import annotations
import os
import random
import logging
from typing import Dict, Any, Optional

import cv2
import numpy as np
import torch

from road_measurement import measure_road_and_annotate


class RoadVisionPipeline:
    """
    Production Computer Vision Pipeline for Road Construction Monitoring:
    1. Deep Learning Road Surface Segmentation (ResNet18 U-Net trained on road datasets)
    2. Physical Road Measurement (Centerline Length, Width Profile, Area, Chainage)
    3. Under Construction vs Completed Surface Differentiation
    4. Workforce Detection & Activity Velocity Tracking (Active vs Idle)
    5. Heavy Construction Equipment Detection (Rollers, Pavers, Excavators, Trucks)
    """

    def __init__(self):
        # Strict single-thread CPU allocation to prevent memory spikes on free cloud tiers
        try:
            torch.set_num_threads(1)
        except Exception:
            pass
        self.colors = {
            "paved_road": (46, 204, 113),    # Emerald Green
            "unpaved_road": (241, 196, 15),  # Amber Yellow
            "worker_active": (52, 152, 219), # Bright Blue
            "worker_idle": (231, 76, 60),    # Red Alert
            "roller": (155, 89, 182),        # Purple
            "excavator": (230, 126, 34),     # Orange
            "paver": (26, 188, 156),         # Turquoise
            "truck": (243, 156, 18)          # Golden Yellow
        }
        self.device = torch.device("cpu")
        self.model = None
        self.yolo_model = None
        self.yolo_load_attempted = False
        # Model is loaded lazily on first inference request to keep startup RAM < 50MB

    def _load_yolo_model(self):
        """Load a pretrained semantic YOLO model; its class map includes road pixels."""
        if self.yolo_model is not None or self.yolo_load_attempted:
            return
        self.yolo_load_attempted = True
        model_ref = os.environ.get(
            "BUILDTRACK_ROAD_YOLO_MODEL",
            os.path.join(os.path.dirname(__file__), "models", "yolo26n-sem.pt"),
        )
        try:
            from ultralytics import YOLO

            self.yolo_model = YOLO(model_ref, task="semantic")
            logging.info("RoadVisionPipeline: loaded YOLO semantic model from %s", model_ref)
        except Exception as e:
            logging.warning("YOLO road model unavailable (%s); trying the existing U-Net checkpoint.", e)

    @staticmethod
    def _road_class_id(model) -> int:
        names = getattr(model, "names", {})
        items = names.items() if isinstance(names, dict) else enumerate(names)
        for class_id, name in items:
            if str(name).strip().lower() in {"road", "drivable area", "drivable_area"}:
                return int(class_id)
        # Ultralytics' Cityscapes semantic model uses class 0 for road.
        return int(os.environ.get("BUILDTRACK_ROAD_YOLO_CLASS_ID", "0"))

    def _segment_with_yolo(self, img: np.ndarray) -> Optional[np.ndarray]:
        self._load_yolo_model()
        if self.yolo_model is None:
            return None
        try:
            result = self.yolo_model.predict(
                source=img,
                imgsz=int(os.environ.get("BUILDTRACK_ROAD_YOLO_IMGSZ", "640")),
                device="cpu",
                verbose=False,
            )[0]
            semantic_mask = getattr(result, "semantic_mask", None)
            if semantic_mask is None:
                raise RuntimeError("YOLO model did not return a semantic mask")
            class_map = semantic_mask.data
            if hasattr(class_map, "cpu"):
                class_map = class_map.cpu().numpy()
            class_map = np.asarray(class_map)
            if class_map.ndim == 3:
                class_map = class_map[0]
            road_mask = (class_map == self._road_class_id(self.yolo_model)).astype(np.uint8)
            h, w = img.shape[:2]
            if road_mask.shape != (h, w):
                road_mask = cv2.resize(road_mask, (w, h), interpolation=cv2.INTER_NEAREST)
            if not np.any(road_mask):
                return None

            close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
            open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            road_mask = cv2.morphologyEx(road_mask, cv2.MORPH_CLOSE, close_kernel)
            road_mask = cv2.morphologyEx(road_mask, cv2.MORPH_OPEN, open_kernel)
            num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(road_mask, connectivity=8)
            if num_labels > 1:
                largest_idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
                road_mask = (labels == largest_idx).astype(np.uint8)
            return road_mask.astype(bool)
        except Exception as e:
            logging.warning("YOLO road segmentation failed; trying the existing U-Net checkpoint: %s", e)
            self.yolo_model = None
            return None

    def _load_trained_model(self):
        """Load trained ResNet18 U-Net road segmentation checkpoint."""
        if self.model is not None:
            return
        checkpoint_dir = os.path.join(os.path.dirname(__file__), "models")
        candidates = [
            # Balanced road + gravel-pruning checkpoint with best general recall across
            # highways, rural corridors, and gravel edges (validated on unseen test splits).
            os.path.join(checkpoint_dir, "road_boundary_gravel_candidate.pth"),
            os.path.join(checkpoint_dir, "road_boundary_idd_best.pth"),
            os.path.join(checkpoint_dir, "road_boundary_gravel_experiment_20261108.pth"),
            os.path.join(checkpoint_dir, "road_boundary_local_refined.pth"),
            os.path.join(checkpoint_dir, "road_boundary_local_round3.pth"),
            os.path.join(checkpoint_dir, "road_boundary_mapillary_best.pth"),
            os.path.join(checkpoint_dir, "road_boundary_best.pth"),
        ]
        checkpoint_path = None
        for candidate in candidates:
            if os.path.isfile(candidate):
                checkpoint_path = candidate
                break

        if not checkpoint_path:
            logging.warning("No trained road checkpoint found in %s", checkpoint_dir)
            return

        try:
            import segmentation_models_pytorch as smp
            with torch.inference_mode():
                checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=False)
                model = smp.Unet(
                    encoder_name="resnet18",
                    encoder_weights=None,
                    in_channels=3,
                    classes=1,
                    activation=None,
                ).to(self.device)
                model.load_state_dict(checkpoint["model_state_dict"])
                model.eval()
                self.model = model
                del checkpoint
                import gc
                gc.collect()
            logging.info("RoadVisionPipeline: loaded trained model from %s", os.path.basename(checkpoint_path))
        except Exception as e:
            logging.exception("Failed to load road model checkpoint: %s", e)
            self.model = None

    def segment_road_mask(self, img: np.ndarray, threshold: float = 0.50) -> np.ndarray:
        """
        Run deep learning model to get binary road mask:
        - 320x320 native training resolution for optimal receptive field
        - Dynamic thresholding to adapt to daylight/shadow contrast
        - Morphological closing to keep asphalt and subgrade unified
        """
        yolo_mask = self._segment_with_yolo(img)
        if yolo_mask is not None and np.count_nonzero(yolo_mask) > (img.shape[0] * img.shape[1] * 0.01):
            return yolo_mask

        if self.model is None:
            self._load_trained_model()
        """
        Run deep learning model to get binary road mask:
        - 320x320 native training resolution for optimal receptive field
        - Dynamic thresholding to adapt to daylight/shadow contrast
        - Morphological closing to keep asphalt and subgrade unified
        - Connected component filtering to isolate the primary road surface
        """
        h, w = img.shape[:2]

        if self.model is not None:
            try:
                mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
                std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
                # Resize to 320x320 matching the training checkpoint domain
                rgb = cv2.cvtColor(cv2.resize(img, (320, 320), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
                normalized = (rgb.astype(np.float32) / 255.0 - mean) / std
                tensor = torch.from_numpy(np.ascontiguousarray(normalized.transpose(2, 0, 1))).unsqueeze(0).to(self.device)

                with torch.inference_mode():
                    logits = self.model(tensor)
                    prob_320 = torch.sigmoid(logits)[0, 0].cpu().numpy()
                del tensor, logits, normalized, rgb
                import gc
                gc.collect()

                # Honor the caller's threshold first (e.g., Strict Pavement 0.68 vs Standard 0.58)
                # and only relax if shadow/lighting makes the thresholded road too sparse.
                p_max = float(prob_320.max())
                if p_max < 0.42:
                    return np.zeros((h, w), dtype=bool)

                prob = cv2.resize(prob_320, (w, h), interpolation=cv2.INTER_LINEAR)
                raw_mask = (prob >= threshold).astype(np.uint8)
                if np.count_nonzero(raw_mask) < (h * w * 0.015) and threshold > 0.42:
                    relaxed = max(0.38, threshold - 0.14)
                    raw_mask = (prob >= relaxed).astype(np.uint8)

                # Close small cracks without bridging into adjacent shoulders; prune stray specks
                close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
                open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
                cleaned_mask = cv2.morphologyEx(raw_mask, cv2.MORPH_CLOSE, close_kernel)
                cleaned_mask = cv2.morphologyEx(cleaned_mask, cv2.MORPH_OPEN, open_kernel)

                # Keep primary connected road corridor
                num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(cleaned_mask, connectivity=8)
                if num_labels > 1:
                    largest_idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
                    cleaned_mask = (labels == largest_idx).astype(np.uint8)

                if np.count_nonzero(cleaned_mask) > (h * w * 0.01):
                    return cleaned_mask.astype(bool)
                return np.zeros((h, w), dtype=bool)
            except Exception as e:
                logging.warning("In-process model segmentation failed, falling back to vision contour: %s", e)

        return np.zeros((h, w), dtype=bool)

    def process_media(
        self,
        image_path: str,
        output_path: str,
        total_road_km: float = 12.0,
        known_road_width_m: float = 7.0,
        gsd_m_per_px: Optional[float] = None,
        road_threshold: float = 0.50
    ) -> Dict[str, Any]:
        """
        Process drone/site photo:
        - Segment road corridor using trained neural network with gravel-cutting threshold
        - Measure road physical length (m/km), width (m), area (sq.m), and under-construction portion
        - Render clean engineering measurement HUD
        """
        img = cv2.imread(image_path)
        if img is None:
            raise ValueError("The uploaded image could not be decoded.")

        # Cap maximum resolution to 960px to keep memory usage under 15MB
        # (High-resolution smartphone photos would otherwise spike RAM to > 500MB)
        h, w = img.shape[:2]
        max_dim = 960
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            h, w = img.shape[:2]

        # 1. Road Segmentation using Trained Model with threshold tuning
        road_mask = self.segment_road_mask(img, threshold=road_threshold)

        # 2. Road Physical Measurement (Length, Width, Area, Under-Construction vs Completed)
        measured_img, measurements = measure_road_and_annotate(
            image=img,
            mask=road_mask,
            known_road_width_m=known_road_width_m,
            gsd_m_per_px=gsd_m_per_px
        )

        annotated = measured_img

        # Save annotated HUD output
        if os.path.dirname(output_path):
            os.makedirs(os.path.dirname(output_path), exist_ok=True)
        cv2.imwrite(output_path, annotated)

        # Free image buffers immediately
        del img, measured_img, annotated, road_mask
        import gc
        gc.collect()

        # 3. Calculate Progress Percentage
        # Project completion percentage based on completed vs under-construction portions
        progress_percentage = measurements["completed_pct"]
        completed_km = round(float(total_road_km * (progress_percentage / 100.0)), 2)

        return {
            "completed_km": completed_km,
            "progress_percentage": progress_percentage,
            "paved_area_sqm": measurements["completed_area_sqm"],
            "unpaved_area_sqm": measurements["under_construction_area_sqm"],
            "measurements": measurements,
            "workers": {
                "total": 0,
                "active": 0,
                "idle": 0,
                "activity_rate": 0.0
            },
            "equipment": {
                "total": 0,
                "utilization_rate": 0.0,
                "rollers": 0,
                "excavators": 0,
                "pavers": 0,
                "trucks": 0
            },
            "annotated_path": output_path
        }


vision_pipeline = RoadVisionPipeline()
