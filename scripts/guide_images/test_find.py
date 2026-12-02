"""Offline check of the stopping rule: failed searches must never complete a guide.
Run: python3 -I scripts/guide_images/test_find.py   (no network used; exits 1 on failure)"""
import sys, os, io, json, glob, shutil, importlib.util, urllib.request, socket
ROOT=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec=importlib.util.spec_from_file_location("find", ROOT+"/scripts/guide_images/find.py")
F=importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
F.time.sleep=lambda *_:None
os.environ.pop("DEEPSEEK_API_KEY",None)
from PIL import Image
buf=io.BytesIO(); Image.new("RGB",(400,300),(200,30,30)).save(buf,"JPEG"); JPG=buf.getvalue()
MODE={"c":"empty","o":"empty"}
class R(io.BytesIO): pass
def fake(req, timeout=None):
    url=req.full_url if hasattr(req,"full_url") else req
    if url.startswith("https://img.test/"): return R(JPG)
    k="c" if "wikimedia" in url else "o" if "openverse" in url else None
    if k is None: raise socket.timeout("other")
    m=MODE[k]
    if m=="timeout": raise socket.timeout("injected")
    if m=="empty": return R(json.dumps({"query":{"pages":{}}} if k=="c" else {"results":[]}).encode())
    if m=="one":  # one CC0 candidate from openverse
        return R(json.dumps({"results":[{"url":"https://img.test/a.jpg","license":"cc0","license_version":"1.0",
          "foreign_landing_url":"https://x.test/a","creator":"Tester","title":"A"}]}).encode())
urllib.request.urlopen=fake; F.urllib.request.urlopen=fake
slug=sys.argv[1] if len(sys.argv)>1 else "are-my-old-coins-worth-anything"
import tempfile; TMP=tempfile.mkdtemp()
RES={}
def run(out):
    sys.argv=["find.py","--out",out,"--slug",slug,"--count","1"]; F.main()
    st=json.load(open(f"{out}/{slug}/state.json"))
    return st, glob.glob(f"{out}/{slug}/r*/candidates.json")
def case(name, modes):
    out=f"{TMP}/{name}"; shutil.rmtree(out,ignore_errors=True)
    for c,o in modes:
        MODE.update(c=c,o=o); st,cands=run(out)
    pts=st["points"]; print(f"== {name}: complete={st['complete']} done={[p.get('done',False) for p in pts]} dry={[p.get('dry',0) for p in pts]} cand_files={len(cands)}")
    RES[name]=(st["complete"],len(cands))
    return st,cands
case("both_timeout_x3",[("timeout","timeout")]*3)
case("one_timeout_x3",[("timeout","empty")]*3)
st,c=case("timeout_then_recover",[("timeout","timeout")]*2+[("empty","one")])
if c: print("   candidate:",json.load(open(c[0]))["points"][0]["candidates"][0]["code"], json.load(open(c[0]))["points"][0]["candidates"][0].get("creator"), json.load(open(c[0]))["points"][0]["candidates"][0].get("license"))
case("two_empty_rounds",[("empty","empty")]*2)

ok = (RES["both_timeout_x3"]==(False,0) and RES["one_timeout_x3"]==(False,0)
      and RES["timeout_then_recover"]==(False,1) and RES["two_empty_rounds"]==(True,0))
print("PASS" if ok else "FAIL", RES); sys.exit(0 if ok else 1)
