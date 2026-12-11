"""Automatically select licensed guide photos with an open-source CLIP model.

The selector is fail-closed: every target needs a section, visual description, and
optional comparison tag. A pick is written only when the best image clears both
an absolute similarity threshold and the margin over the runner-up. Ambiguous
targets stay blocked for another search round; they are never handed to Jason.
"""
import argparse
import glob
import io
import json
import os
import urllib.request

from PIL import Image

UA = "ThriftyFlippazGuidePhotos/1.0 (https://thriftyflippaz.com; thriftyflippaz@gmail.com)"


def fetch_image(url):
    if os.path.exists(url):
        return Image.open(url).convert("RGB")
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    return Image.open(io.BytesIO(urllib.request.urlopen(request, timeout=60).read())).convert("RGB")


def choose_candidate(candidates, scores, used, threshold=0.24, margin=0.02):
    ranked = sorted(
        ((float(score), candidate) for candidate, score in zip(candidates, scores)
         if candidate.get("image") not in used),
        key=lambda pair: pair[0], reverse=True)
    if not ranked or ranked[0][0] < threshold:
        return None, "no candidate cleared the visual threshold"
    second = ranked[1][0] if len(ranked) > 1 else -1.0
    if ranked[0][0] - second < margin:
        return None, "top candidates were visually ambiguous"
    return {**ranked[0][1], "visual_score": round(ranked[0][0], 4)}, None


class ClipScorer:
    def __init__(self, model_name):
        import torch
        from transformers import CLIPModel, CLIPProcessor
        self.torch = torch
        self.model = CLIPModel.from_pretrained(model_name)
        self.processor = CLIPProcessor.from_pretrained(model_name)
        self.model.eval()

    def score(self, description, images):
        inputs = self.processor(text=[description] * len(images), images=images,
                                return_tensors="pt", padding=True)
        with self.torch.no_grad():
            outputs = self.model(**inputs)
        image_vectors = outputs.image_embeds / outputs.image_embeds.norm(dim=-1, keepdim=True)
        text_vectors = outputs.text_embeds / outputs.text_embeds.norm(dim=-1, keepdim=True)
        return (image_vectors * text_vectors).sum(dim=-1).tolist()


def select_round(round_dir, scorer, threshold, margin):
    candidate_path = os.path.join(round_dir, "candidates.json")
    picks_path = os.path.join(round_dir, "picks.json")
    if os.path.exists(picks_path) or os.path.exists(os.path.join(round_dir, "applied.json")):
        return {"result": "unchanged", "round": round_dir}
    payload = json.load(open(candidate_path, encoding="utf-8"))
    picks, blocked, used, selected_points = [], [], set(), []
    for point in payload.get("points", []):
        required = [point.get("section"), point.get("description"), point.get("anchor")]
        if not all(isinstance(value, str) and value.strip() for value in required):
            blocked.append({"point": point.get("point"), "reason": "target lacks automatic section, description, or anchor"})
            continue
        candidates = point.get("candidates") or []
        images, usable = [], []
        for candidate in candidates:
            try:
                images.append(fetch_image(candidate["image"]))
                usable.append(candidate)
            except Exception as error:
                blocked.append({"point": point.get("point"), "candidate": candidate.get("code"),
                                "reason": f"image could not be decoded: {error}"})
        if not usable:
            blocked.append({"point": point.get("point"), "reason": "no decodable licensed candidate"})
            continue
        scores = scorer.score(point["description"], images)
        winner, reason = choose_candidate(usable, scores, used, threshold, margin)
        if not winner:
            blocked.append({"point": point.get("point"), "reason": reason})
            continue
        used.add(winner["image"])
        selected_points.append(point.get("point"))
        picks.append({
            "code": winner["code"],
            "section": point["section"],
            "anchor": point["anchor"],
            "tag": point.get("tag"),
            "caption": point["description"],
            "alt": point.get("alt") or point["description"],
            "verdict": "correct",
            "visualScore": winner["visual_score"]
        })
    result = "pass" if picks and not blocked else "blocked"
    receipt = {"result": result, "selected": len(picks), "blocked": blocked}
    json.dump(receipt, open(os.path.join(round_dir, "selection.json"), "w"), indent=2)
    if picks:
        json.dump({"mode": "automatic", "figures": picks}, open(picks_path, "w"), indent=2)
        state_path = os.path.join(os.path.dirname(round_dir), "state.json")
        if os.path.exists(state_path):
            state = json.load(open(state_path, encoding="utf-8"))
            for point in state.get("points", []):
                if point.get("point") in selected_points:
                    point["done"] = True
                    point["satisfied"] = True
            state["complete"] = all(point.get("done") for point in state.get("points", []))
            json.dump(state, open(state_path, "w"), indent=2)
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--slug")
    parser.add_argument("--model", default="openai/clip-vit-base-patch32")
    parser.add_argument("--threshold", type=float, default=0.24)
    parser.add_argument("--margin", type=float, default=0.02)
    args = parser.parse_args()
    pattern = os.path.join(args.data, args.slug or "*", "r*", "candidates.json")
    excluded = set(os.environ.get('GUIDE_PHOTO_EXCLUDE', '').split(','))
    paths = [p for p in sorted(glob.glob(pattern))
             if os.path.basename(os.path.dirname(os.path.dirname(p))) not in excluded]
    scorer = ClipScorer(args.model) if paths else None
    receipts = [select_round(os.path.dirname(path), scorer, args.threshold, args.margin)
                for path in paths]
    print(json.dumps(receipts, indent=2))
    if any(item["result"] == "blocked" for item in receipts):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
