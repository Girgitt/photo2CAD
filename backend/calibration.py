"""Deterministic planar calibration. Image coordinates: x right, y down."""
from math import ceil, hypot, cos, sin, radians
from typing import Literal
import numpy as np
from pydantic import BaseModel, Field, model_validator
from PIL import Image

MAX_OUTPUT_PIXELS = 40_000_000
MIN_DISTANCE_MM = 0.001

class Point(BaseModel):
    x: float = Field(ge=0, allow_inf_nan=False)
    y: float = Field(ge=0, allow_inf_nan=False)

class Pair(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    axis: Literal['X', 'Y']
    a: Point
    b: Point
    distance_mm: float = Field(ge=MIN_DISTANCE_MM, le=10000, allow_inf_nan=False)
    role: Literal['fit', 'check'] = 'fit'

class Crop(BaseModel):
    """Rectangle in the rotated source frame (pixel boundary coordinates)."""
    x: float = Field(ge=0, allow_inf_nan=False)
    y: float = Field(ge=0, allow_inf_nan=False)
    width: float = Field(ge=1, allow_inf_nan=False)
    height: float = Field(ge=1, allow_inf_nan=False)

class Calibration(BaseModel):
    pairs: list[Pair] = Field(default_factory=list, max_length=200)
    mode: Literal['axis', 'affine'] = 'axis'
    pixels_per_mm: float = Field(default=20, ge=1, le=100, allow_inf_nan=False)
    tolerance_mm: float = Field(default=.2, gt=0, le=10, allow_inf_nan=False)
    rotation_deg: float = Field(default=0, ge=-180, le=180, allow_inf_nan=False)
    crop: Crop | None = None
    @model_validator(mode='after')
    def unique_ids(self):
        if len({p.id for p in self.pairs}) != len(self.pairs):
            raise ValueError('Pair IDs must be unique')
        return self

def rectangle(x, y, w, h):
    return np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]], dtype=float)


def orientation(width, height, angle):
    """Clockwise rotation in y-down coordinates; translate into a positive frame."""
    c, s = cos(radians(angle)), sin(radians(angle))
    c = 0. if abs(c)<1e-12 else c
    s = 0. if abs(s)<1e-12 else s
    rot = np.array([[c,-s],[s,c]])
    corners = rectangle(0,0,width,height) @ rot.T
    lo = corners.min(axis=0); hi = corners.max(axis=0)
    return rot, -lo, hi-lo


def vector(p, rot):
    v = rot @ np.array([p.b.x-p.a.x, p.b.y-p.a.y], dtype=float)
    axis = 0 if p.axis == 'X' else 1
    if abs(v[axis]) < 1:
        raise ValueError(f'Pair {p.id}: separation along {p.axis} must be at least one pixel')
    return v if v[axis] > 0 else -v

def validate_bounds(config, width, height):
    rot, translation, extent = orientation(width,height,config.rotation_deg)
    if config.crop:
        c = config.crop
        if c.x+c.width > extent[0]+1e-7 or c.y+c.height > extent[1]+1e-7:
            raise ValueError('Crop outside rotated image frame')
        # The rotated bounding box includes empty corners. Require a positive
        # area intersection with the actual source, using separating axes of
        # both rectangles (the crop axes are covered by the frame bounds).
        source = rectangle(0,0,width,height) @ rot.T + translation
        roi = rectangle(c.x,c.y,c.width,c.height)
        for axis in rot.T:
            a, b = source @ axis, roi @ axis
            if min(a.max(),b.max())-max(a.min(),b.min()) <= 1e-9:
                raise ValueError('Crop does not overlap the source photograph')
    for p in config.pairs:
        for q in (p.a,p.b):
            if q.x > width-1 or q.y > height-1:
                raise ValueError(f'Pair {p.id}: point outside image')
        if hypot(p.b.x-p.a.x,p.b.y-p.a.y)<1:
            raise ValueError(f'Pair {p.id}: endpoints must be at least one pixel apart')

def solve(config: Calibration, width: int, height: int):
    validate_bounds(config,width,height)
    rot, translation, extent = orientation(width,height,config.rotation_deg)
    vectors = {p.id: vector(p,rot) for p in config.pairs}
    pairs = [p for p in config.pairs if p.role == 'fit']
    if not pairs:
        raise ValueError('Add at least one fit pair')
    axes = {p.axis for p in pairs}
    warnings = []
    if config.mode == 'affine':
        if config.rotation_deg:
            warnings.append('Affine mode aligns the result to reference axes; it can cancel manual fine rotation. Use independent X/Y scaling for an explicit rotation.')
        if axes != {'X','Y'}:
            raise ValueError('Affine mode requires fit pairs on both axes')
        v = np.stack([vectors[p.id] for p in pairs])
        target = np.array([[p.distance_mm,0] if p.axis=='X' else [0,p.distance_mm] for p in pairs])
        if np.linalg.cond(v) > 100:
            raise ValueError('Reference vectors are nearly collinear or severely unbalanced; choose better distributed pairs')
        mat = np.linalg.lstsq(v, target, rcond=None)[0].T
        if np.linalg.det(mat) <= 0 or np.linalg.cond(mat) > 100:
            raise ValueError('Invalid or unstable affine fit; check pair directions')
    else:
        scales = {}
        for axis in axes:
            pp = [p for p in pairs if p.axis==axis]
            x = np.array([abs(vectors[p.id][0 if axis=='X' else 1]) for p in pp])
            y = np.array([p.distance_mm for p in pp])
            scales[axis] = float(x@y/(x@x))
        if len(scales)==1:
            scales.setdefault('X', next(iter(scales.values())))
            scales.setdefault('Y', next(iter(scales.values())))
            warnings.append('Only one calibrated axis: the other axis assumes the same scale; verify it independently.')
        mat = np.diag([scales['X'],scales['Y']])
    if not np.isfinite(mat).all():
        raise ValueError('Invalid scale')
    try:
        inverse = np.linalg.inv(mat * config.pixels_per_mm)
    except np.linalg.LinAlgError as exc:
        raise ValueError('Singular calibration transformation') from exc
    if not np.isfinite(inverse).all():
        raise ValueError('Invalid inverse transformation')
    residuals=[]
    for p in config.pairs:
        v = mat @ vectors[p.id]
        idx = 0 if p.axis=='X' else 1
        error = float(v[idx]-p.distance_mm)
        cross = float(v[1-idx])
        combined = hypot(error,cross)
        residuals.append(dict(id=p.id,axis=p.axis,role=p.role,measured_mm=p.distance_mm,
            predicted_mm=float(v[idx]),error_mm=error,cross_axis_mm=cross,vector_error_mm=combined,
            within_tolerance=combined<=config.tolerance_mm))
    if any(not r['within_tolerance'] for r in residuals):
        warnings.append('Some references exceed tolerance (including off-axis displacement). Review point placement, camera alignment and depth.')
    check_axes = {p.axis for p in config.pairs if p.role == 'check'}
    if not check_axes:
        warnings.append('No independent check pairs; fit residuals are not proof of absolute accuracy.')
    elif check_axes != {'X', 'Y'}:
        warnings.append('Independent check missing on ' + ('Y' if 'X' in check_axes else 'X') + ' axis.')
    if 1 / config.pixels_per_mm > config.tolerance_mm:
        warnings.append('Output pixel pitch exceeds the selected tolerance; increase export resolution.')
    # Fit axes in the rotated frame, but render straight from the original in one pass.
    if config.crop:
        c = config.crop
        frame_corners = rectangle(c.x,c.y,c.width,c.height)
    else:
        # Avoid extra white padding when affine calibration cancels manual rotation.
        frame_corners = rectangle(0,0,width,height) @ rot.T + translation
    corners = frame_corners @ mat.T
    lo = corners.min(axis=0); hi = corners.max(axis=0)
    source_matrix = mat @ rot
    offset = mat @ translation - lo
    ppm = config.pixels_per_mm
    size = [max(1,ceil(float(x)*ppm-1e-9)) for x in hi-lo]
    if max(size)>20000 or size[0]*size[1]>MAX_OUTPUT_PIXELS:
        raise ValueError('Output too large; lower pixels/mm or correct the measured references (limit 40 MP, 20,000 px per side)')
    # output coordinates = ppm * (source_matrix @ original coordinates + offset)
    output_pairs = [dict(id=p.id, a=(ppm*(source_matrix@np.array([p.a.x,p.a.y])+offset)).tolist(),
                         b=(ppm*(source_matrix@np.array([p.b.x,p.b.y])+offset)).tolist()) for p in config.pairs]
    return dict(mode=config.mode, matrix_mm_per_px=source_matrix.tolist(), offset_mm=offset.tolist(),
                rotation_deg=config.rotation_deg, crop=config.crop.model_dump() if config.crop else None,
                rotated_frame_width_px=float(extent[0]), rotated_frame_height_px=float(extent[1]),
                crop_polygon_output_px=((corners-lo)*ppm).tolist() if config.crop else None,
                pixels_per_mm=ppm, output_width_px=size[0],output_height_px=size[1],
                width_mm=size[0]/ppm,height_mm=size[1]/ppm,
                calibrated_axes=sorted(axes),residuals=residuals,output_pairs=output_pairs,
                warnings=warnings,coordinate_system='x right, y down; output origin at raster upper-left')

def render(image: Image.Image, result):
    matrix = np.array(result['matrix_mm_per_px'])
    ppm = result['pixels_per_mm']
    inverse = np.linalg.inv(matrix*ppm)
    offset = -inverse @ (np.array(result['offset_mm'])*ppm)
    coeffs = [*inverse[0],offset[0],*inverse[1],offset[1]]
    output = image.convert('RGB').transform((result['output_width_px'],result['output_height_px']),
            Image.Transform.AFFINE,coeffs, resample=Image.Resampling.BICUBIC,fillcolor=(255,255,255))
    polygon = result.get('crop_polygon_output_px')
    if polygon is not None:
        # Test pixel centres against the four crop edges. This also handles
        # fractional final raster pixels and skewed affine crop boundaries.
        # Chunk the calculation to bound temporary memory at the 40 MP limit.
        w,h = output.size
        xs = np.arange(w,dtype=float)[None,:]+.5
        vertices = np.asarray(polygon)
        for start in range(0,h,128):
            end = min(start+128,h)
            ys = np.arange(start,end,dtype=float)[:,None]+.5
            outside = np.zeros((end-start,w),dtype=bool)
            for a,b in zip(vertices,np.roll(vertices,-1,axis=0)):
                dx,dy = b-a
                outside |= dx*(ys-a[1])-dy*(xs-a[0]) < -1e-8*hypot(dx,dy)
            if outside.any():
                mask = Image.fromarray(outside.astype(np.uint8)*255)
                output.paste('white',(0,start,w,end),mask)
    return output


def export_filename(view, result):
    return f"{view}_W{result['width_mm']:.6f}mm_H{result['height_mm']:.6f}mm.png"
