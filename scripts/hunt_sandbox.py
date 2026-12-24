"""Apply the tested read-only refresh option to this runner's disposable checkout."""
from pathlib import Path
path=Path(__file__).with_name('video_timeline.py')
s=path.read_text()
for old,new in [('def refresh(d, work):','def refresh(d, work, *, persist=True):'),('if result != old:','if persist and result != old:')]:
    assert s.count(old)==1
    s=s.replace(old,new)
path.write_text(s)
