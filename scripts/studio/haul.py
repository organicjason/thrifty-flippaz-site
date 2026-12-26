"""Explicit multi-find haul, hand-selected inputs only. Output is a silent private review."""

import argparse
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
import edit_examples as edits
from edit_examples import require, filled, frame
import motion
from effects_library import quality_profile
from render import GREEN, GOLD, CREAM, WHITE, J, M, logo, encode_args

FPS = motion.FPS
W, H = 1080, 1920


def money(cents):
    require(frame(cents), "Amounts must be nonnegative integer cents")
    return f"${cents // 100:,}" + (f".{cents % 100:02d}" if cents % 100 else "")


def words(row, *keys):
    for k in keys:
        require(filled(row.get(k)) and "\n" not in row[k], "Missing or invalid " + k)


def price(row, key):
    record = row[key]
    require(record["kind"] == key, "Price basis mismatch")
    words(record, "source", "date")
    if key == "sold":
        require("shipping_cents" in record, "Record shipping or explicit unknown")
        if record["shipping_cents"] is not None:
            money(record["shipping_cents"])
    return money(record["cents"])


def card(item):
    """A detail card uses the same reading time as a comp. Never convert an ask into a sale."""
    words(item, "unit", "name", "src", "evidence", "decision")
    kind = item["kind"]
    if kind == "detail":
        words(item, "detail")
        return "comparison", [("LOOK CLOSER", item["detail"])]
    if kind == "joke":
        words(item, "setup", "punchline")
        return "joke", [(item["setup"], item["punchline"])]
    if kind == "retail_question":
        words(item, "question")
        return "retail_sold", [
            ("SIMILAR ITEM  /  RETAIL ASK", price(item, "retail")),
            ("YOUR CALL", item["question"]),
        ]
    require(kind in ("sold", "retail_sold"), "Unknown card")
    sold = price(item, "sold")
    shipping = item["sold"]["shipping_cents"]
    suffix = "  /  SHIPPING UNKNOWN" if shipping is None else "  +  " + money(shipping) + " SHIPPING"
    proof = ("SIMILAR ITEM SOLD" + suffix, sold)
    if kind == "sold":
        return "comparison", [proof]
    return "retail_sold", [("RETAIL ASK", price(item, "retail")), proof]


def assemble(data):
    require(
        data["format"] == "goodwill_haul_v1"
        and data["category"] == "the_hunt"
        and data["scope"] == "single_outing",
        "Select the specific multi-find format",
    )
    items = data["items"]
    require(2 <= len(items) <= 6, "This layout needs two to six distinct first-trip finds")
    require(len({i["unit"] for i in items}) == len(items), "Duplicate find")
    require(len({i["src"] for i in items}) == len(items), "Duplicate item picture")
    words(data, "place", "opening", "aside", "setup", "question", "closing", "last_line")
    cards = [card(item) for item in items]
    steps = [x[0] for x in cards]
    count = steps.count("comparison")
    require(
        count and steps == ["comparison"] * count + [s for s in ("joke", "retail_sold") if s in steps],
        "Place reading cards first, then at most one joke and one two-part card",
    )
    receipt = data["receipt"]
    words(receipt, "source")
    require(sorted(receipt["units"]) == sorted(i["unit"] for i in items), "Receipt does not match finds")
    cost = receipt["cents"]
    money(cost)
    if any("paid_cents" in i for i in items):
        require(
            all(frame(i.get("paid_cents")) for i in items)
            and sum(i["paid_cents"] for i in items) == cost,
            "Receipt amount mismatch",
        )
    trip = data.get("return_trip")
    omit = []
    if "joke" not in steps:
        omit.append("joke")
    if "retail_sold" not in steps:
        omit.append("comparison_pair")
    extra = 0
    if trip is None:
        omit.append("return_trip")
    else:
        words(trip, "source", "reason", "purpose", "first", "second", "unit_name")
        require(
            len(set(trip["units"])) == len(trip["units"]) == 2
            and set(trip["units"]).isdisjoint(receipt["units"]),
            "Need two different additional finds",
        )
        money(trip["unit_cents"])
        extra = 2 * trip["unit_cents"]
    require(
        trip is not None or "{extra}" not in data["last_line"], "Remove return callback for one trip"
    )
    example = deepcopy(edits.catalog()["the_hunt"][data["format"]])
    # This is an explicit selection of the reference beats. Preserve their exact cue offsets.
    expanded = []
    for name, step in edits.expand(example, omit, {"comparison": count}):
        step = dict(step, id=name)
        step.pop("repeat", None)
        if name == "discovery":
            step.update(frames=trip["frames"], cues=trip["cues"])
            require(set(step["cues"]) == {"first_mark", "second_item"}, "Time both discoveries")
            edits.check_cues(step["frames"], step["cues"], name)
            require(step["cues"]["first_mark"] < step["cues"]["second_item"], "Reversed discovery")
        expanded.append(step)
    example["steps"] = expanded
    plan = edits.timeline(example)
    plan.update(
        mode="private_preview",
        first_count=len(items),
        paid_cents=cost,
        extra_cents=extra,
        total_cents=cost + extra,
    )
    media = data["shots"]
    required = set()
    card_index = 0
    for s in plan["shots"]:
        name = s["id"]
        if name.split(".")[0] in steps:
            idx = card_index
            card_index += 1
            item = items[idx]
            s.update(
                index=idx,
                src=item["src"],
                kind=item["kind"],
                readouts=cards[idx][1],
                decision=item["decision"],
            )
            if item["kind"] in ("detail", "retail_question"):
                s["direction"] = item["decision"]
            if item["kind"] == "retail_question":
                s["cues"]["question"] = s["cues"].pop("switch_to_sold")
        else:
            required.add(name)
            entry = media[name]
            words(entry, "decision", "evidence")
            if name != "subtotal":
                words(entry, "src")
                s["src"] = entry["src"]
            s["decision"] = entry["decision"]
            if name == "close":
                s["direction"] = entry["decision"]
    require(set(media) == required, "Extra or missing shot. Remove unused return footage.")
    return plan


def on_delivery_clock(plan):
    """The hand edit is written in 24 fps reference frames. Same seconds at the delivery rate."""
    plan = deepcopy(plan)
    for s in plan["shots"]:
        s["cues"] = {k: motion.F(v) for k, v in s["cues"].items()}
        s["start"], s["end"] = motion.F(s["start"]), motion.F(s["end"])
    plan.update(fps=FPS, frames=motion.F(plan["frames"]))
    return plan


def checked_media(data, plan, directory):
    """Bind each prepared clip to the exact bytes reviewed, before decoding any picture."""
    seen = set()
    for shot in plan["shots"]:
        if "src" not in shot:
            continue
        name = shot["src"]
        path = directory / name
        require(path.name == name and not path.is_symlink() and path.is_file(), "Missing local source")
        review = data["approved_media"][name]
        require(
            review["private"] is False and review["role"] == shot["id"], "Wrong role or private picture"
        )
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        require(digest == review["sha256"], "Changed " + shot["id"])
        if "index" in shot:
            require(path.suffix.lower() in (".png", ".jpg", ".jpeg"), "Use a reviewed product still")
            require(digest not in seen, "Duplicate item picture under another filename")
            seen.add(digest)
        if path.suffix.lower() == ".mp4":
            require(
                edits.probe(path, FPS) == shot["end"] - shot["start"], "Conform clip to reviewed shot length"
            )
        else:
            require(
                path.suffix.lower() in (".jpg", ".png", ".jpeg")
                and shot["id"] not in ("discovery", "confirmation"),
                "Expected real discovery footage",
            )


@lru_cache(maxsize=16)
def badge(width):
    mark = logo()
    return mark.resize((width, round(width * mark.height / mark.width)), Image.Resampling.LANCZOS)


def text_layer(txt, size, color, width=920, mono=False):
    font = M if mono else J
    for pts in range(size, max(23, int(size * 0.56)), -2):
        f = font(pts)
        x, y, r, b = f.getbbox(txt)
        if r - x <= width:
            layer = Image.new("RGBA", (r - x + 4, b - y + 4))
            ImageDraw.Draw(layer).text((2 - x, 2 - y), txt, font=f, fill=color)
            return layer
    raise ValueError("Shorten caption to fit safe width")


def plate(shot, data, plan):
    """Build text once. Cue frames are offsets from the hand edit, never seconds rounded to beats."""
    name = shot["id"]
    cues = {k: v - shot["start"] for k, v in shot["cues"].items()}
    layers = []

    def line(txt, y, size=86, color=WHITE, at=0, until=None, mono=False, x=80, width=920):
        layers.append((text_layer(txt, size, color, width, mono), x, y, at, until))

    def marker(y):
        line(data["place"].upper(), y, 31, GOLD, mono=True)

    trip = data.get("return_trip")
    if "index" in shot:
        i = shot["index"]
        item = data["items"][i]
        line(f'{i+1:02}   /   {len(data["items"]):02}     THE HAUL', 1008, 31, GREEN, mono=True)
        line(item["name"], 1085, 86, GREEN)
        swap = cues.get("switch_to_sold", cues.get("question"))
        for k, (label, value) in enumerate(shot["readouts"]):
            at = swap if k else 0
            until = None if k else swap
            line(label.upper(), 1254, 33, GREEN, at, until, True)
            line(value, 1332, 104, GREEN, cues.get("punchline", at), until)
    elif name == "arrival":
        marker(1020)
        line(data["opening"], 1112, 90)
        line(data["aside"], 1254, 88, GOLD, cues["aside"])
    elif name == "question":
        line(data["setup"], 1070)
        line(data["question"], 1195, 91, GOLD, cues["gold_visible"])
    elif name == "subtotal":
        line(f'{plan["first_count"]} finds.', 1080, 110)
        line(money(plan["paid_cents"]) + " total.", 1228, 114, GOLD, cues["cost"])
        if data.get("observation"):
            line(data["observation"], 1400, 59, WHITE, cues["cost"] + motion.F(20))
    elif name == "return":
        line(trip["reason"], 1170, 88)
        line(trip["purpose"], 1290, 90, GOLD, motion.F(7))
    elif name == "discovery":
        line(trip["first"], 1450, 84, WHITE, cues["first_mark"], cues["second_item"])
        line(trip["second"], 1450, 84, GOLD, cues["second_item"])
    elif name == "second_cost":
        line(trip["unit_name"], 1130)
        line(money(trip["unit_cents"]) + " each.", 1260, 100, GOLD, motion.F(5))
    elif name == "close":
        a, b = plan["paid_cents"], plan["extra_cents"]
        total = f"{money(a)} + {money(b)} = {money(a+b)}" if trip else f"TOTAL   {money(a)}"
        line(total, 1025, 47, GOLD, mono=True)
        line(data["closing"], 1148, 86)
        line(data["last_line"].replace("{extra}", money(plan["extra_cents"])), 1270, 86, GOLD, motion.F(7))
        line("@thriftyflippaz", 1460, 37, CREAM, motion.F(13), mono=True)
    return layers


def picture(path):
    with Image.open(path) as im:
        return np.asarray(ImageOps.exif_transpose(im).convert("RGB"))


def backgrounds(s, data, directory):
    n = s["end"] - s["start"]
    if s["id"] == "subtotal":
        assets = [picture(directory / i["src"]) for i in data["items"]]
        for f in range(n):
            canvas = Image.new("RGB", (W, H), GREEN)
            for row, group in enumerate(
                (assets[: (len(assets) + 1) // 2], assets[(len(assets) + 1) // 2 :])
            ):
                w = (W - 16) // len(group)
                for col, img in enumerate(group):
                    tile = motion.photo(img, w - 12, 450, 1 + 0.045 * f / n, 0.5, 0.5)
                    canvas.paste(Image.fromarray(tile), (14 + col * w, 94 + row * 462))
            yield canvas
        return
    path = directory / s["src"]
    if path.suffix.lower() == ".mp4":
        cap = cv2.VideoCapture(str(path))
        try:
            for _ in range(n):
                ok, rgb = cap.read()
                require(ok, "Clip ended before reviewed cut")
                yield Image.fromarray(cv2.cvtColor(cv2.resize(rgb, (W, H)), cv2.COLOR_BGR2RGB))
        finally:
            cap.release()
    else:
        asset = picture(path)
        for f in range(n):
            zoom = motion.zoom_at({"piece": "callout"}, f, n)
            height = 960 if "index" in s or s["id"] in ("arrival", "close") else H
            yield Image.fromarray(motion.photo(asset, W, height, zoom, 0.5, 0.5))


def composite(s, image, layers, f):
    name = s["id"]
    if "index" in s or name in ("arrival", "close"):
        card = "index" in s
        canvas = Image.new("RGB", (W, H), CREAM if card else GREEN)
        top = (image.height - 960) // 2
        canvas.paste(image.crop((0, top, W, top + 960)), (0, 0))
        ImageDraw.Draw(canvas).rectangle((0, 950, W, 962), fill=GOLD)
        mark = badge(205)
        canvas.paste(mark, (796, 862), mark)
    else:
        canvas = image
        if name not in ("subtotal", "confirmation"):
            canvas.paste((0, 0, 0), (0, 660, W, H), shade())
        mark = badge(168)
        canvas.paste(mark, (65, 145), mark)
    for tile, x, y, at, until in layers:
        if f < at or (until is not None and f >= until):
            continue
        a = motion.ease((f - at + 1) / motion.F(9))
        mask = tile.getchannel("A")
        if a < 1:
            mask = mask.point(lambda p: round(p * a))
        canvas.paste(tile, (x, y + round(32 * (1 - a))), mask)
    return canvas


@lru_cache(maxsize=1)
def shade():
    return Image.fromarray(np.linspace(0, 217, H - 660, dtype=np.uint8)[:, None]).resize((W, H - 660))


def render(data, directory, output):
    plan = on_delivery_clock(assemble(data))
    checked_media(data, plan, directory)
    require(output.suffix == ".mp4" and not output.exists(), "Choose a fresh .mp4")
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        result = Path(tmp) / "haul.mp4"
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "pipe:0",
            "-an",
            *encode_args(quality_profile()),
            "-movflags",
            "+faststart",
            str(result),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
            try:
                for shot in plan["shots"]:
                    layers = plate(shot, data, plan)
                    for f, bg in enumerate(backgrounds(shot, data, directory)):
                        enc.stdin.write(composite(shot, bg, layers, f).tobytes())
            finally:
                enc.stdin.close()
        require(
            enc.returncode == 0 and edits.probe(result, FPS) == plan["frames"], "Incorrect delivery length"
        )
        output.hardlink_to(result)
    return plan


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()
    content = json.loads(args.input.read_text())
    draft = (
        render(content, args.input.resolve().parent, args.preview) if args.preview else assemble(content)
    )
    print(json.dumps(draft, indent=2))
