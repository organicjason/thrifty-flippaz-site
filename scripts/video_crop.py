"""Export an approved original recording window. Never synthesize message text."""
import argparse
import json
from pathlib import Path
import subprocess

from video_api import file_hash, need


def export(labels, source, output):
    row = labels.get(file_hash(source), {})
    crop = row.get('crop', {})
    need(row.get('use')=='buyer_message' and crop.get('reviewed') is True
         and crop.get('source_only') is True, 'missing reviewed source window')
    x,y,w,h,start,end = [crop[field] for field in ('x','y','w','h','start_ms','end_ms')]
    need(all(type(n) is int and n>=0 for n in (x,y,w,h,start,end))
         and w*h>0 and start<end and not any(n%2 for n in (x,y,w,h)), 'invalid crop')
    stream = json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0',
        '-show_entries','stream=width,height,duration:stream_side_data=rotation',
        '-of','json',str(source)]))['streams'][0]
    need(x+w<=stream['width'] and y+h<=stream['height'] and end<=float(stream['duration'])*1000
         and not any(r.get('rotation') for r in stream.get('side_data_list',[])), 'outside reviewed source')
    need(output.suffix=='.mp4' and not output.exists(), 'choose new mp4')
    subprocess.run(['ffmpeg','-nostdin','-n','-v','error','-ss',str(start/1000),'-t',str((end-start)/1000),
        '-i',str(source),'-map','0:v:0','-an','-map_metadata','-1','-map_chapters','-1',
        '-vf',f'crop={w}:{h}:{x}:{y},fps=30','-c:v','libx264','-profile:v','high','-crf','9',
        '-preset','fast','-pix_fmt','yuv420p','-movflags','+faststart',str(output)],check=True)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ('labels','source','output'):
        cli.add_argument(field,type=Path)
    args = cli.parse_args()
    export(json.loads(args.labels.read_text())['labels'],args.source,args.output)
