"""Shared editorial reference and offline briefs. Read only. No publishing or model calls."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOOK = json.loads((ROOT / "config/running_jokes.json").read_text())
BIBLE = json.loads((ROOT / "config/story_bible.json").read_text())
THREADS = {t["id"]:t for t in BOOK["threads"]}
BEATS = {t["id"]+"/"+b["id"]:b for t in THREADS.values() for b in t["beats"]}


def brief(request, receipts):
    """Select a single direction, scoped to one story. Never generate factual claims."""
    series = request.get("series")
    kind = request.get("kind")
    route = BIBLE["series"][series] if series else {}
    content = request.get("content_type") or route.get("content_type") or BOOK["post_kinds"].get(kind)
    surface = BOOK["surfaces"][content]
    if kind and BOOK["post_kinds"][kind] != content:
        raise ValueError("Conflicting post purpose")
    if series and route["content_type"] != content:
        raise ValueError("Conflicting series")
    style = request.get("profile") or (route["profiles"][0] if series else BIBLE["content_defaults"][content])
    if style not in route.get("profiles",BIBLE["profiles"]):
        raise ValueError("Unsupported edit profile")
    channels = {"poster":BOOK["visual_language"]["poster"],
                "video":BOOK["visual_language"][style]}
    result = dict(story=request["story"], content_type=content, goal=surface["goal"],
                  treatment=surface["treatment"], profile=style, formats=channels,
                  voice=BOOK["voice"], rules=list(BOOK["rules"]),
                  callback=None, status="preview", publish=False)
    if not request.get("story") or request.get("stage") != "review" or not request.get("sources"):
        return dict(result,status="hold")
    evidence = request.get("evidence",{})
    # An ordinary no-find trip is not an editorial story. The reference must be
    # a checked owner note, not a model-written explanation or inferred mood.
    if series == "Empty_Handed" and not (isinstance(evidence.get("owner_requested_empty_handed_story"), str)
                                          and evidence["owner_requested_empty_handed_story"].strip()):
        return dict(result,status="hold")
    if kind == "first_look":
        preview = request.get("preview",{})
        if not (request.get("unit") and request["unit"]==preview.get("subject") and
                preview.get("id")=="first-look-"+request["unit"] and preview.get("purpose")=="first_look"
                and preview.get("stage")=="review" and type(preview.get("asking_cents")) is int
                and preview["asking_cents"]>0 and set(request["sources"])<=set(preview.get("sources",[]))):
            return dict(result,status="hold")
        evidence = dict(evidence,first_look_ready=preview["id"])
    elif "first_look_ready" in evidence:
        evidence = {k:v for k,v in evidence.items() if k!="first_look_ready"}

    prior, seen = [], set()
    for r in receipts:
        # A cross-post shares one creative ID. A draft or render never advances a thread.
        if not (r.get("media_id") or r.get("fb_id") or r.get("destination_id")):
            continue
        if kind=="first_look" and r.get("post_id")==preview["id"]:
            return dict(result,status="hold")
        if r.get("creative_id") and r.get("beat") in BEATS and r["creative_id"] not in seen:
            seen.add(r["creative_id"])
            prior.append(r)
    # Reusable owner series may repeat the gag in a different verified episode,
    # but a receipt from the same story (or an older receipt lacking story identity) still suppresses it.
    episode_prior = [r for r in prior if not route.get("repeatable") or not r.get("story") or r["story"] == request["story"]]
    used = {r["beat"] for r in episode_prior}
    passed = {name:max((i for i,b in enumerate(t["beats"]) if name+"/"+b["id"] in used),
                       default=-1) for name,t in THREADS.items()}
    previous = prior[-1]["beat"].split("/")[0] if prior else None
    options = route.get("editorial_threads", BOOK["modes"].get(kind,surface["threads"]))
    choices = []
    for index,name in enumerate(options):
        thread = THREADS[name]
        for position,beat in enumerate(thread["beats"]):
            key = name+"/"+beat["id"]
            refs = [evidence.get(k) for k in beat["requires"]]
            if not all(isinstance(x,str) and x.strip() for x in refs):
                continue
            if position <= passed[name]:
                # First Dibs can introduce another unit without repeating the same copy.
                if name!="first_dibs" or kind!="first_look" or position!=0:
                    continue
            if name=="first_dibs" and kind=="first_look" and position:
                continue
            if name=="first_dibs" and kind!="first_look":
                if not request.get("unit") or not any(
                    r.get("post_id")=="first-look-"+request["unit"] and
                    r["beat"]=="first_dibs/preview" for r in prior):
                    continue
            choices.append(((name!=previous,position,-index),name,key,beat,refs))
    if not choices:
        return result
    _,name,key,beat,refs = max(choices,key=lambda x:x[0])
    thread = THREADS[name]
    last = next((r for r in reversed(episode_prior) if r["beat"].startswith(name+"/")),None)
    result["callback"] = dict(beat=key,stage=beat["stage"],evidence=refs,
        bridge=thread["bridge"], visual=thread["visual"], sample_only=beat["example"],
        last_used=last["beat"] if last else None,
        direction="Use the visual cue and let the new fact carry it." if name==previous else
                  "Choose the bridge or the line. One is enough.")
    if key in used:
        result["callback"].update(sample_only=None,
            direction="New item. Lead with its distinctive detail, price and early access. Write a fresh invitation.")
    return result


def reference():
    lines = ["# "+BOOK["title"],"",BOOK["premise"],"","## Catch someone up in one post","",
             "> "+BOOK["catch_up"],"","## The week",""]
    lines += ["- "+r for r in BOOK["rhythm"]]
    lines += ["", "## Voice", "", BOOK["voice"]]
    lines += ["","## The running jokes","","These are writing references. Examples are drafts. Use a line only when its trigger is true.",""]
    for t in THREADS.values():
        lines += ["### "+t["title"],"",t["premise"],"","**Origin**  "+t["origin"],"",
                  "**Where we are**  "+t["status"],"","**What to watch for**  "+t["next_step"],"",
                  "**Catch-up line**  “"+t["bridge"]+"”","","**Visual cue**  "+t["visual"],"",
                  "| Stage | What happened | Possible line |","| --- | --- | --- |"]
        for b in t["beats"]:
            lines.append(f'| {b["stage"].capitalize()} | {b["trigger"]} | {b["example"]} |')
        lines.append("")
    lines += ["## The same voice across the business","","| Content | Viewer payoff | Direction |","| --- | --- | --- |"]
    for key,s in BOOK["surfaces"].items():
        lines.append('| '+key.replace('_',' ').capitalize()+' | '+s['goal']+' | '+s['treatment']+' |')
    lines += ["","## How it looks",""]
    for key,s in BOOK["visual_language"].items():
        lines.append("- **"+key.replace("_"," ").title()+"**  "+s)
    lines += ["","## Editorial checks",""]+["- "+r for r in BOOK["rules"]]
    lines += ["","## How Claude and Codex carry a joke forward","",
              "Read the [Story Bible](../config/story_bible.json) and [shared reference](../config/running_jokes.json). "
              "For each new milestone, add a beat to the same thread with a new ID, observable trigger, evidence keys and a draft line. "
              "Keep past IDs stable. Refresh this page with `python3 scripts/editorial/continuity.py --reference > docs/RUNNING_JOKES.md`. "
              "Run `python3 -m unittest discover -s scripts/editorial`.","","### Private previews","",
              "Run `python3 scripts/editorial/continuity.py /path/to/private-input.json`. The JSON contains a request and a receipts array. "
              "The request names a story, a Story Bible series or content_type or post kind, stage, source IDs and evidence. "
              "Evidence keys come from the reference. Values are source references checked for that story. The selector cannot verify an assertion on its own. "
              "Use only reviewed data. For First Dibs pass the original first_look preview and the matching unit.","",
              "Pass receipts in publication order with creative_id, post_id, beat and media_id, fb_id or destination_id. "
              "Keep the exact line, channel, date, story, evidence and result with the private receipt. "
              "One creative shared across platforms counts once. Previously delivered beats remain in history. "
              "If all supported lines have been used, let the footage carry the story until something changes. "
              "The live queue and Studio are unchanged. The result is a private brief with publishing disabled.",""]
    return "\n".join(lines)


def voice_cases():
    """Offline, owner-derived judgement fixtures; never injected into a writing prompt."""
    cases=json.loads((Path(__file__).with_name("voice_benchmark.json")).read_text())
    ids=[c["id"] for c in cases]
    if len(ids)!=len(set(ids)) or {c["expected"] for c in cases}!={"accept","reject"}:
        raise ValueError("Voice benchmark has duplicate IDs or missing classes")
    if not all(c["case"].strip() and c["reason"].strip() and c["source"].strip() for c in cases):
        raise ValueError("Incomplete voice benchmark case")
    return cases


def blind_voice_cases():
    # Stable mixed order, no labels or source provenance to leak the answer.
    import random
    cases=[dict(id=c["id"],case=c["case"]) for c in voice_cases()]
    random.Random(20261220).shuffle(cases)
    return cases


def score_voice(predictions):
    """Score independent evaluator decisions, not writing quality or a finished MP4."""
    cases={c["id"]:c for c in voice_cases()}
    if not isinstance(predictions,list):
        raise ValueError("Voice decisions must be a list")
    supplied={}
    for p in predictions:
        if (not isinstance(p,dict) or p.get("id") not in cases or
                p["id"] in supplied or p.get("verdict") not in ("accept","reject") or
                not isinstance(p.get("reason"),str) or not p["reason"].strip()):
            raise ValueError("Each benchmark case needs exactly one verdict and reason")
        supplied[p["id"]]=p
    if set(supplied)!=set(cases):
        raise ValueError("Incomplete voice benchmark decisions")
    wrong=[dict(id=id,expected=c["expected"],verdict=supplied[id]["verdict"],
                reason=c["reason"],source=c["source"])
           for id,c in cases.items() if supplied[id]["verdict"]!=c["expected"]]
    positives=sum(c["expected"]=="accept" for c in cases.values())
    false_accept=sum(w["expected"]=="reject" for w in wrong)
    false_reject=sum(w["expected"]=="accept" for w in wrong)
    # Do not pass a reviewer that holds all content, or admits a known off-voice case.
    accepted=positives-false_reject
    return dict(status="COMPLETED" if false_accept==0 and accepted*10>=positives*9 else "FAILED",
                cases=len(cases),correct=len(cases)-len(wrong),false_accepts=false_accept,
                false_rejects=false_reject,approved_recognized=accepted,approved_total=positives,
                mismatches=wrong,scope="offline judgement labels; no generated copy, audio or final render verified")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    arg = parser.add_mutually_exclusive_group(required=True)
    arg.add_argument("--reference",action="store_true")
    arg.add_argument("--voice-cases",action="store_true")
    arg.add_argument("--score-voice",type=Path)
    arg.add_argument("input",type=Path,nargs="?")
    args = parser.parse_args()
    if args.reference:
        print(reference(),end="")
    elif args.voice_cases:
        print(json.dumps(blind_voice_cases(),indent=2,ensure_ascii=False))
    elif args.score_voice:
        report=score_voice(json.loads(args.score_voice.read_text()))
        print(json.dumps(report,indent=2,ensure_ascii=False))
        raise SystemExit(report["status"]!="COMPLETED")
    else:
        data = json.loads(args.input.read_text())
        print(json.dumps(brief(data["request"],data["receipts"]),indent=2,ensure_ascii=False))
