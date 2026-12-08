#!/usr/bin/env python3
"""Brain2 deterministic masked image-enhancement pilot (NOT the PhotoCraft Rust engine).

RGBA-safe local median denoise, color/contrast, and optional unsharp mask.
A binary mask gates every output pixel. The alpha channel is ALWAYS preserved.
"""
import argparse
import hashlib
import json
from pathlib import Path
from PIL import Image, ImageFilter, ImageEnhance

def sha(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def enhance_region(source:Image.Image,mask:Image.Image,denoise:bool=True,contrast:float=1.08,sharp:float=0.6)->tuple[Image.Image,dict]:
    if source.size!=mask.size: raise ValueError('Mask size differs from source')
    src=source.convert('RGBA')
    # Explicit non-interpolated binary mask, avoiding off-by-one bounds and soft blur outside edit region.
    m=mask.convert('L').point(lambda px:255 if px>=128 else 0)
    base=src.convert('RGB')
    work=base.filter(ImageFilter.MedianFilter(3)) if denoise else base
    if contrast!=1.0:work=ImageEnhance.Contrast(work).enhance(contrast)
    if sharp>0:work=work.filter(ImageFilter.UnsharpMask(radius=1.3,percent=round(sharp*130),threshold=3))
    edited=work.convert('RGBA');edited.putalpha(src.getchannel('A'))
    result=Image.composite(edited,src,m)
    old=list(src.getdata());new=list(result.getdata());ms=list(m.getdata())
    outside=sum(1 for p,q,c in zip(old,new,ms) if c==0 and p!=q)
    changed_inside=sum(1 for p,q,c in zip(old,new,ms) if c!=0 and p!=q)
    if outside:raise RuntimeError(f'Mask locality violated on {outside} pixels')
    if src.getchannel('A').tobytes()!=result.getchannel('A').tobytes():raise RuntimeError('Alpha channel was changed')
    return result,{'total_pixels':len(ms),'locked_pixels':ms.count(0),'mutable_pixels':len(ms)-ms.count(0),'changed_outside_mask':outside,'changed_inside_mask':changed_inside,'alpha_exact':True}

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--mask',required=True);p.add_argument('--output',required=True);p.add_argument('--no-denoise',action='store_true');p.add_argument('--contrast',type=float,default=1.08);p.add_argument('--sharp',type=float,default=0.6)
    a=p.parse_args()
    with Image.open(a.input) as src,Image.open(a.mask) as mask:
        result,metrics=enhance_region(src,mask,not a.no_denoise,a.contrast,a.sharp)
        dst=Path(a.output);dst.parent.mkdir(parents=True,exist_ok=True);result.save(dst)
    print(json.dumps({'label':'LOCAL_BRAIN2_PILOT_NOT_PHOTOCRAFT','input_sha256':sha(a.input),'mask_sha256':sha(a.mask),'output_sha256':sha(a.output),**metrics},indent=2))
if __name__=='__main__':main()
