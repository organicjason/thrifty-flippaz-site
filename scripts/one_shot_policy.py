"""Fail closed on new provider credential entry points or unbounded model workflow changes."""
import pathlib
import re
import sys
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
AUTH = ("github.event_name == 'workflow_dispatch' && inputs.authorize_ai == true && "
        "github.actor == github.repository_owner && github.triggering_actor == github.repository_owner && "
        "github.run_attempt == 1 && github.ref_name == 'production/cloudflare'")
KEY = "${{ " + AUTH + " && secrets.CHATGBTAPI || '' }}"
# Approved by Jay, 2026-12-25: Studio may also run on this one draft branch, still only when he starts it by hand,
# one try, under the same daily cap. Remove when the branch merges.
TEST_AUTH = AUTH.replace("github.ref_name == 'production/cloudflare'", "(github.ref_name == 'production/cloudflare' || github.ref_name == 'codex/studio-optical-acquisition-20261224')")
TEST_KEY = "${{ " + TEST_AUTH + " && secrets.CHATGBTAPI || '' }}"
ALLOWED = {'guide-improve.yml': ('build-guide', 3), 'studio.yml': ('reel', 1),
           'video-pipeline.yml': ('intake', 1)}
PROVIDER = re.compile(r'secrets\.(?:CHATGBTAPI|OPENAI[^\s}]*|DEEPSEEK[^\s}]*|ANTHROPIC[^\s}]*|GEMINI[^\s}]*|CLAUDE[^\s}]*|AI_API_KEY)', re.I)

def audit(root):
    errors=[]
    workflows={}
    counts={}
    for path in sorted((root/'.github/workflows').glob('*.y*ml')):
        try:
            raw=path.read_text()
            w=yaml.load(raw,Loader=yaml.BaseLoader)
            workflows[path.name]=w
            if path.name != 'studio.yml' and re.search(r'uses:.*?/studio\.yml(?:@|\s|$)',raw):
                errors.append(f'{path.name}: automatic Studio invocation forbidden')
            matches=PROVIDER.findall(raw)
            if not matches:
                continue
            if path.name not in ALLOWED:
                errors.append(f'{path.name}: unapproved model credential'); continue
            job_id,max_count=ALLOWED[path.name]
            if path.name=='video-pipeline.yml':
                # Existing workflow job may use the independent process name; resolve only the named key location.
                keyed=[j for j,job in w['jobs'].items() if any('OPENAI_API_KEY' in (st.get('env') or {}) for st in job.get('steps', []))]
                if len(keyed)!=1:
                    errors.append(f'{path.name}: expected exactly one provider job'); continue
                job_id=keyed[0]
            job=w['jobs'][job_id]
            keyed=[st['env']['OPENAI_API_KEY'] for st in job.get('steps',[]) if 'OPENAI_API_KEY' in (st.get('env') or {})]
            auth,gate=(TEST_AUTH,TEST_KEY) if path.name=='studio.yml' else (AUTH,KEY)
            if keyed != [gate]*max_count or len(matches)!=max_count:
                errors.append(f'{path.name}: model key must use exact owner/dispatch/first-attempt gate')
            counts[path.name]=len(keyed)
            if not job.get('timeout-minutes') or int(job['timeout-minutes']) > 90:
                errors.append(f'{path.name}: missing bounded timeout')
            if path.name!='video-pipeline.yml':
                if not str(job.get('if','')).startswith(auth): errors.append(f'{path.name}: model job is not owner-only')
                if set(w['on'])-{'workflow_dispatch','schedule'}: errors.append(f'{path.name}: recursive trigger')
            if w['on']['workflow_dispatch']['inputs']['authorize_ai'].get('default')!='false':
                errors.append(f'{path.name}: authorization must default false')
            if path.name!='guide-improve.yml' and 'write' in (job.get('permissions') or w.get('permissions') or {}).values():
                errors.append(f'{path.name}: model job has repository write capability')
        except Exception as exc:
            errors.append(f'{path.name}: invalid or missing policy structure: {exc}')
    if set(counts)!=set(ALLOWED):
        errors.append('model credential inventory changed; manual policy review required')
    guide=workflows['guide-improve.yml']['jobs']
    final=guide.get('finalize-candidate',{})
    if (set(final.get('needs',[]))!={'build-guide','open-candidate','check-candidate','promote-candidate'} or
        'always()' not in final.get('if','') or not any(st.get('run')=='bash scripts/one_shot_finalize.sh' for st in final.get('steps',[]))):
        errors.append('guide: missing terminal candidate cleanup')
    retired=workflows['deepseek-agent.yml']
    if set(retired['on'])!={'workflow_dispatch'} or retired['permissions']!={'contents':'read'}:
        errors.append('generic agent must stay retired and read-only')
    recovery=workflows['workbench-recovery.yml']
    if 'GUIDE_PAID_RETRIES_AUTHORIZED' in str(recovery):
        errors.append('recovery must not authorize paid retries')
    check=workflows['pr-check.yml']
    if not any('scripts/one_shot_policy.py' in st.get('run','') for job in check['jobs'].values() for st in job.get('steps',[])):
        errors.append('Site check missing policy gate')
    return errors

if __name__=='__main__':
    errors=audit(ROOT)
    for e in errors: print(e,file=sys.stderr)
    if errors: sys.exit(1)
    print('One-shot policy passed: all workflow credentials gated, agent retired, cleanup and CI present')
