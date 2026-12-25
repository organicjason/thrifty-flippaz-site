"""Physical-plate preparation for the registered native acquisition effect.
Reuse Studio's actual snap_in source-time curve and FFmpeg motion-interpolated
plate; all graphics/optical deformation remain in the existing Blender scene."""
import json, subprocess
from pathlib import Path
from edit_compiler import ramp_positions
from motion import FPS
from effects_library import lossless_args

def prepare(root, manifest):
    root=Path(root);m=json.loads(Path(manifest).read_text())
    w,h=m['resolution'];n=m['approach_frames'];count=m['interpolated_frames']
    # Use the exact existing Studio time map, with dense optical-flow source samples.
    positions=[round(p) for p in ramp_positions(n,count,'snap_in')]
    assert positions[0]==0 and positions[-1]==count-1
    src=root/'media'/'interpolated.mp4';out=root/'media'/'prepared-plate.mp4'
    dec=subprocess.Popen(['ffmpeg','-v','error','-i',str(src),'-frames:v',str(count),'-vf',f'scale={w}:{h}:flags=lanczos','-f','rawvideo','-pix_fmt','rgb24','-'],stdout=subprocess.PIPE)
    enc=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{w}x{h}','-r',str(FPS),'-i','-','-an','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv444p',*lossless_args(),str(out)],stdin=subprocess.PIPE)
    index=-1;frame=None;size=w*h*3
    try:
        for p in positions:
            while index<p:
                frame=dec.stdout.read(size);index+=1
                if len(frame)!=size:raise RuntimeError('Acquisition interpolation plate incomplete')
            enc.stdin.write(frame)
        # Intentional natural landing of the live motion into the held sharp frame.
        for _ in range(m['frames']-n):enc.stdin.write(frame)
    finally:
        dec.stdout.close();dec.terminate();dec.wait();enc.stdin.close()
        if enc.wait()!=0:raise RuntimeError('Acquisition plate encode failed')
    (root/'source-time-map.json').write_text(json.dumps({'preset':'snap_in','positions':positions,'input_rate':96,'output_rate':FPS},indent=2))
    return out
