"""
GSD (Ground Sample Distance) Calibration Utilities

Helps users calculate accurate meters-per-pixel scale from drone camera specifications.
This ensures road length, width, and area measurements are physically accurate.
"""

from typing import Dict
from dataclasses import dataclass


@dataclass
class CameraSpecs:
    """Drone camera sensor specifications"""
    sensor_width_mm: float   # Width of camera sensor in millimeters
    sensor_height_mm: float  # Height of camera sensor in millimeters
    focal_length_mm: float   # Focal length of lens in millimeters
    image_width_px: int      # Image width in pixels
    image_height_px: int     # Image height in pixels


@dataclass
class CalibrationResult:
    """GSD calibration result with all relevant metrics"""
    gsd_m_per_px: float       # Ground Sample Distance (meters per pixel)
    gsd_cm_per_px: float      # Ground Sample Distance (centimeters per pixel)
    m_per_px: float           # Alias for gsd_m_per_px for consistency
    cm_per_px: float          # Alias for gsd_cm_per_px
    cm_per_min: float         # Centimeters per minimum feature size
    ground_coverage_m: float  # Total ground coverage width in meters
    ground_coverage_h: float  # Total ground coverage height in meters
    pixel_aspect_ratio: float # Ratio of width to height in pixels


def calculate_gsd(
    altitude_m: float,
    sensor_width_mm: float,
    sensor_height_mm: float,
    focal_length_mm: float,
    image_width_px: int,
    image_height_px: int,
) -> float:
    """Calculate Ground Sample Distance (GSD) in meters per pixel."""
    if focal_length_mm <= 0:
        raise ValueError("Focal length must be positive")
    if altitude_m <= 0:
        raise ValueError("Altitude must be positive")
    if sensor_width_mm <= 0 or sensor_height_mm <= 0:
        raise ValueError("Sensor dimensions must be positive")
    if image_width_px <= 0 or image_height_px <= 0:
        raise ValueError("Image pixel dimensions must be positive")

    return (altitude_m * sensor_width_mm) / (focal_length_mm * image_width_px)


def get_calibration_result(
    altitude_m: float,
    camera: CameraSpecs,
) -> CalibrationResult:
    """Compute complete GSD calibration result from altitude and camera specs."""
    gsd_m_per_px = calculate_gsd(
        altitude_m,
        camera.sensor_width_mm,
        camera.sensor_height_mm,
        camera.focal_length_mm,
        camera.image_width_px,
        camera.image_height_px,
    )

    return CalibrationResult(
        gsd_m_per_px=gsd_m_per_px,
        gsd_cm_per_px=gsd_m_per_px * 100,
        m_per_px=gsd_m_per_px,
        cm_per_px=gsd_m_per_px * 100,
        cm_per_min=gsd_m_per_px * 100 * 60,
        ground_coverage_m=gsd_m_per_px * camera.image_width_px,
        ground_coverage_h=gsd_m_per_px * camera.image_height_px,
        pixel_aspect_ratio=camera.image_width_px / camera.image_height_px,
    )


COMMON_DRONES: Dict[str, CameraSpecs] = {
    "DJI Mini 3 Pro": CameraSpecs(
        sensor_width_mm=6.17,
        sensor_height_mm=4.55,
        focal_length_mm=2.4,
        image_width_px=4000,
        image_height_px=3000,
    ),
    "DJI Mini 3": CameraSpecs(
        sensor_width_mm=6.17,
        sensor_height_mm=4.55,
        focal_length_mm=2.4,
        image_width_px=4000,
        image_height_px=3000,
    ),
    "DJI Air 3": CameraSpecs(
        sensor_width_mm=13.2,
        sensor_height_mm=8.8,
        focal_length_mm=3.4,
        image_width_px=5472,
        image_height_px=3648,
    ),
    "DJI Mavic 3": CameraSpecs(
        sensor_width_mm=13.2,
        sensor_height_mm=8.8,
        focal_length_mm=4.7,
        image_width_px=5280,
        image_height_px=3520,
    ),
    "DJI Mavic 3 Classic": CameraSpecs(
        sensor_width_mm=13.2,
        sensor_height_mm=8.8,
        focal_length_mm=4.7,
        image_width_px=5280,
        image_height_px=3520,
    ),
    "DJI Mavic 3 Cine": CameraSpecs(
        sensor_width_mm=13.2,
        sensor_height_mm=8.8,
        focal_length_mm=4.7,
        image_width_px=5184,
        image_height_px=3456,
    ),
    "DJI Mavic 2 Pro": CameraSpecs(
        sensor_width_mm=13.2,
        sensor_height_mm=8.8,
        focal_length_mm=10.0,
        image_width_px=5472,
        image_height_px=3648,
    ),
    "DJI Phantom 4 Pro V2": CameraSpecs(
        sensor_width_mm=13.2,
        sensor_height_mm=8.8,
        focal_length_mm=8.8,
        image_width_px=4000,
        image_height_px=3000,
    ),
    "DJI Mini 2": CameraSpecs(
        sensor_width_mm=6.17,
        sensor_height_mm=4.55,
        focal_length_mm=2.4,
        image_width_px=4000,
        image_height_px=3000,
    ),
    "Custom": CameraSpecs(
        sensor_width_mm=6.0,
        sensor_height_mm=4.5,
        focal_length_mm=2.0,
        image_width_px=4000,
        image_height_px=3000,
    ),
}
