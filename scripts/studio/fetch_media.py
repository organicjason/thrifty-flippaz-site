"""Fetch a plan's Drive originals into a media folder (Actions only; Claude's workspace can't
reach large Drive files). Plan "drive" maps filename -> Drive ID, or filename -> {id, crop, blur}:
  crop: ffmpeg crop "w:h:x:y" applied to video/image before rendering
  blur: list of "w:h:x:y" boxes (after crop) to blur, e.g. buyer names and avatars (AGENTS.md: keep
        buyer details out of view).
HEIC photos are converted to JPEG. The filename in the plan is what the shots' "src" uses."""
import json, os, subprocess, sys, glob, shutil

plan, media, conf = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(media, exist_ok=True)
for name, spec in json.load(open(plan)).get('drive', {}).items():
    spec = spec if isinstance(spec, dict) else {'id': spec}
    tmp = os.path.join('dl', spec['id'])
    os.makedirs(tmp, exist_ok=True)
    subprocess.run(['rclone', '--config', conf, 'backend', 'copyid', 'g:', spec['id'], tmp + '/'], check=True)
    src = glob.glob(tmp + '/*')[0]
    out = os.path.join(media, name)
    if src.lower().endswith('.heic'):
        try:
            from pillow_heif import register_heif_opener  # bundles the HEVC decoder iPhone photos need
            from PIL import Image, ImageOps
            register_heif_opener()
            jpg = src + '.jpg'
            ImageOps.exif_transpose(Image.open(src)).convert('RGB').save(jpg, quality=92)
            src = jpg
        except Exception as e:
            print('skipped', name, '(HEIC decode failed:', e, ')')
            continue
    vf = []
    if spec.get('crop'):
        vf.append(f"crop={spec['crop']}")
    if spec.get('crop') or spec.get('blur'):
        chain = '[0:v]' + (','.join(vf) if vf else 'null') + '[c]'
        cur = 'c'
        for i, box in enumerate(spec.get('blur', [])):
            w, h, x, y = box.split(':')
            chain += f';[{cur}]split[m{i}][s{i}];[s{i}]crop={w}:{h}:{x}:{y},boxblur=24:3[b{i}];[m{i}][b{i}]overlay={x}:{y}[o{i}]'
            cur = f'o{i}'
        args = ['ffmpeg', '-v', 'error', '-y', '-i', src, '-filter_complex', chain, '-map', f'[{cur}]']
        if out.lower().endswith(('.mp4', '.mov')):
            args += ['-an', '-c:v', 'libx264', '-crf', '16', '-preset', 'veryfast', '-pix_fmt', 'yuv420p']
        else:
            args += ['-frames:v', '1', '-q:v', '2']
        subprocess.run(args + [out], check=True)
    else:
        shutil.move(src, out)
    print('staged', name)
