"""Measured surface texture binding for native spatial titles.
The source is the reviewed plane of the actual plate, not an example image.
"""
from pathlib import Path
import cv2
import numpy as np

PROFILES = {
    'concrete': {'roughness': .92, 'relief': .50, 'bump_strength': .34, 'bump_distance': .009, 'tone': .78},
    'asphalt': {'roughness': .98, 'relief': .55, 'bump_strength': .55, 'bump_distance': .014, 'tone': .85},
    # Artistic presets for explicitly reviewed planar surfaces, not measured PBR.
    'wood': {'roughness': .68, 'relief': .25, 'bump_strength': .22, 'bump_distance': .005, 'tone': .86},
    'metal': {'roughness': .45, 'relief': .10, 'bump_strength': .10, 'bump_distance': .002, 'tone': .90, 'metallic': .65},
    'tile': {'roughness': .56, 'relief': .15, 'bump_strength': .14, 'bump_distance': .003, 'tone': .90},
    'stone': {'roughness': .88, 'relief': .40, 'bump_strength': .32, 'bump_distance': .008, 'tone': .82},
}

GRAIN = .02             # typical fine detail of a rough phone-shot surface; not yet tuned on real plates


def adapt(profile, detail):
    """The reviewed kind sets the look; the actual surface decides how rough it is, within 40% either way."""
    measured = float(np.std(detail))
    scale = min(1.4, max(.6, measured/GRAIN))
    out = dict(profile, bump_strength=round(profile['bump_strength']*scale, 4), relief=round(min(.6, profile['relief']*scale), 4),
               roughness=round(min(1., profile['roughness']*(1+(scale-1)*.25)), 4))
    return out, round(measured, 5)


def sample_surface(plate, corners, aspect, surface, output):
    if surface not in PROFILES:
        raise ValueError('Select a reviewed opaque planar surface with an existing profile')
    corners=np.asarray(corners,dtype=np.float32)
    if corners.shape!=(4,2) or not np.isfinite(corners).all() or not cv2.isContourConvex(corners):
        raise ValueError('Surface needs a reviewed convex plane')
    if not .3<=aspect<=5 or (corners<0).any() or (corners>np.array([539,959])).any():
        raise ValueError('Surface plane outside supported bounds')
    cap=cv2.VideoCapture(str(plate))
    try:
        ok,frame=cap.read()
        if not ok:raise ValueError('Missing actual plate for material sampling')
    finally:cap.release()
    h,w=frame.shape[:2]
    width=max(128,round(512*aspect));height=512
    src=corners*np.array([w/540,h/960],np.float32)
    dst=np.array([[0,0],[width-1,0],[width-1,height-1],[0,height-1]],np.float32)
    patch=cv2.warpPerspective(frame,cv2.getPerspectiveTransform(src,dst),(width,height)).astype(np.float32)/255.
    # Remove coarse illumination and large debris from color, retaining grain
    # and fine local color variation. This is a photo-derived material, not an
    # independently measured albedo/normal scan.
    interior=patch[12:-12,12:-12]
    med=np.median(interior.reshape(-1,3),axis=0)
    high=patch-cv2.GaussianBlur(patch,(0,0),5.5)
    detail=np.clip(high,-.14,.14)
    profile=PROFILES[surface]
    profile,grain=adapt(profile,cv2.cvtColor(np.ascontiguousarray(detail[12:-12,12:-12]),cv2.COLOR_BGR2GRAY))
    color=np.clip(med*profile['tone']+detail*.80,0,1)
    gray=cv2.cvtColor(detail,cv2.COLOR_BGR2GRAY)
    bump=np.clip(.5+gray*2.2,0,1)
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    albedo=output/'surface-color.png';heightmap=output/'surface-height.png'
    if not cv2.imwrite(str(albedo),np.rint(color*255).astype(np.uint8)) or not cv2.imwrite(str(heightmap),np.rint(bump*255).astype(np.uint8)):
        raise RuntimeError('Surface maps failed to write')
    return {**profile,'kind':surface,'measured_grain':grain,'color':str(albedo),'height':str(heightmap),'sample_rgb':med[::-1].tolist(),'dimensions':[width,height]}
