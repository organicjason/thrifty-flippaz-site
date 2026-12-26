"""Generate docs/EDIT_LIBRARY.md from templates/edit_library.json (the source of truth, #258).
    python3 scripts/studio/edit_library_md.py          # write the doc
    python3 scripts/studio/edit_library_md.py --check  # fail if the doc is stale or the data is inconsistent"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC, OUT = os.path.join(ROOT, 'templates/edit_library.json'), os.path.join(ROOT, 'docs/EDIT_LIBRARY.md')
STATUS = {'studio_b': 'built (Studio B)', 'hunt_fx': 'built (hunt reels)', 'remotion': 'built (Reel template)',
          'manual': 'Jay (in Instagram)', 'not_built': 'not built yet', 'video_tools': 'built (video tools cleanup)'}


def validate(d):
    ids = {t['id'] for t in d['techniques']}
    errs = [f"{t['id']}: unknown effect {e}" for t in d['techniques'] for e in t['effects'] if e not in d['effects']]
    errs += [f"{t['id']}: bad status {t['status']}" for t in d['techniques'] if t['status'] not in STATUS]
    errs += [f"{t['id']}: unknown source {t['source']}" for t in d['techniques'] if t['source'] not in d['sources']]
    errs += [f"recipe {r}: unknown technique {i}" for r, l in d['episode_recipes'].items() for i in l if i not in ids]
    errs += [f"{t['id']}: missing 'how'" for t in d['techniques'] if not t.get('how')]
    off = {t['id'] for t in d['techniques'] if t.get('eligible') is False}
    errs += [f"{t['id']}: ineligible without a reason" for t in d['techniques'] if t['id'] in off and not t.get('ineligible')]
    errs += [f"recipe {r}: selects ineligible {i}" for r, l in d['episode_recipes'].items() for i in l if i in off]
    errs += [f"recipe {r}: selects reconstructed chat" for r, l in d['episode_recipes'].items() if 'chat_bubbles' in l]
    errs += [f"effect {e}: no technique" for e in d['effects'] if not any(e in t['effects'] for t in d['techniques'])]
    return errs


def render(d):
    T = {t['id']: t for t in d['techniques']}
    L = ['# Edit library: effects -> techniques', '',
         '_Generated from `templates/edit_library.json` (#258). Edit the JSON, then run `python3 scripts/studio/edit_library_md.py`._', '',
         'The Studio director picks techniques by the effect a beat needs, from this map only. Frame counts are the 24 fps reference measurements; Studio delivers at 30 fps, so multiply by 1.25.', '',
         '## Principles', '']
    L += [f"- {p['rule']}" for p in d['principles']]
    L += ['', '## Effects and what produces them', '']
    for e, desc in d['effects'].items():
        names = [f"{t['name']} ({STATUS[t['status']] if t.get('eligible') is not False else 'not eligible'})" for t in d['techniques'] if e in t['effects']]
        L += [f"**{e.replace('_', ' ').capitalize()}**: {desc}.", '', *[f"- {n}" for n in names], '']
    L += ['## Techniques', '']
    for t in d['techniques']:
        L += [f"### {t['name']}", '', f"*{t['kind']} · {STATUS[t['status']]} · effects: {', '.join(t['effects'])}*", '',
              f"- **What:** {t['what']}", f"- **Why it works:** {t['why']}", f"- **Rule:** {t['rule']}", f"- **Avoid:** {t['avoid']}"]
        if t.get('eligible') is False:
            L.insert(len(L) - 4, f"**Not eligible:** {t['ineligible']}")
            L.insert(len(L) - 4, '')
        if t.get('how'):
            L.append(f"- **How we do it:** {t['how']}")
        if t.get('benchmark'):
            L.append(f"- **Benchmark:** {t['benchmark']}")
        L += [f"- **Source:** {', '.join(d['sources'][t['source']])}", '']
    L += ['## Episode recipes', '']
    for r, ids in d['episode_recipes'].items():
        L.append(f"- **{r.replace('_', ' ').capitalize()}:** " + ' → '.join(T[i]['name'] for i in ids))
    todo = [t for t in d['techniques'] if t['status'] == 'not_built' and t.get('eligible') is not False]
    use = {t['id']: sum(t['id'] in l for l in d['episode_recipes'].values()) for t in todo}
    L += ['', '## Build queue (not built, most-used first)', '']
    L += [f"{i + 1}. {T[k]['name']} (used by {v} recipe{'s' if v != 1 else ''})" for i, (k, v) in enumerate(sorted(use.items(), key=lambda kv: -kv[1]))]
    return '\n'.join(L) + '\n'


if __name__ == '__main__':
    d = json.load(open(SRC))
    errs = validate(d)
    if errs:
        sys.exit('\n'.join(errs))
    md = render(d)
    if '--check' in sys.argv:
        sys.exit(0 if os.path.exists(OUT) and open(OUT).read() == md else 'docs/EDIT_LIBRARY.md is stale')
    open(OUT, 'w').write(md)
    print('wrote', OUT, len(d['techniques']), 'techniques')
