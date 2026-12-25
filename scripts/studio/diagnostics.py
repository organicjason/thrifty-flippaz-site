"""Every rejected decision, named, located and actionable (Jay, 2026-12-25).

A checker used to stop at the first problem and return one sentence. Now a plan is read to the end and each
rejection says which decision it was, what was asked for, what was possible and what production used instead.
The public log gets fixed codes and counts only. Words, names and times stay in the private Drive record.
"""
from collections import Counter
import re


class Problem(str):
    """The same sentence every caller already reads, plus the details behind it."""
    def __new__(cls, text, code=None, **detail):
        self = super().__new__(cls, text)
        self.code = code
        self.detail = detail
        return self


# (pattern, code, what to do about it). Order matters: the first match names the problem.
KNOWN = [(re.compile(a, re.I), code, fix) for a, code, fix in [
    (r'technique cannot execute', 'technique_not_executable', 'Use a technique listed for that slot and piece, or none.'),
    (r'unknown source slot|existing slot ID|source range or suggested slot', 'unknown_slot', 'Choose a slot ID from the catalog.'),
    (r'invalid source/frame selection|frames outside', 'invalid_source_range', 'Choose frames inside the source and its open windows.'),
    (r'still must be a supported photograph', 'invalid_still', 'Use a photograph at frame zero.'),
    (r'piece (?:is not|cannot)|selected piece unavailable|unknown piece', 'piece_not_executable', 'Use a piece that fits the chosen length and picture.'),
    (r'rows needs dur|readable frames', 'not_enough_reading_time', 'Hold the graphic longer or use fewer rows.'),
    (r'needs its own (?:words|rows)', 'graphic_without_content', 'Give the graphic something to say, or show the footage.'),
    (r'readable view|blurry', 'picture_not_readable', 'Pick a clearer moment for a graphic, or show it as plain footage.'),
    (r'copied the placeholder|repeats the saved text', 'source_not_observed', 'Describe what the frames show, in new words.'),
    (r'describe every ordered source', 'source_not_observed', 'Describe every source.'),
    (r'item evidence', 'missing_item_evidence', 'A tag or reveal needs an inspected or confirmed item.'),
    (r'amount in creative copy|number\(s\)|includes a number', 'unsupported_number', 'Only use numbers from the notes, approved speech or the sales record.'),
    (r'evidence interval|supporting interval', 'evidence_interval', 'Keep the chosen evidence on screen for its whole interval.'),
    (r'beats?\b|beat$|series|recipe|profile', 'story_structure', 'Use the beats, recipe and profile of the chosen series.'),
    (r'boundary|sound (?:bridge|handle)|transition', 'cut_connection', 'Say how the two pictures connect and keep sound inside the open window.'),
    (r'montage', 'montage', 'Use at least three plain 1.25 s footage slots of one beat.'),
    (r'speed ramp|cut anchor|graphic anchor', 'timing_control', 'Use timing controls only on footage without speech.'),
    (r'music', 'music_start', 'Choose an offered music start.'),
    (r'caption', 'caption', 'Write the caption from verified facts in the house voice.'),
    (r'benchmark line|hype|exclamation', 'house_voice', 'Rewrite in the house voice.'),
    (r'callback', 'callback', 'Use only an offered published callback.'),
    (r'sensitive|cut second|outside labeled range|source use', 'outside_open_footage', 'Move the cut to open footage.'),
    (r'story set aside', 'story_not_used', 'See the rejected shots above; the story returns when they can be built.'),
    (r'running time', 'running_time', 'Nothing is wrong with the clip; choose fewer clips to keep all of it.'),
    (r'spoken event', 'cuts_spoken_event', 'Choose a range that holds the whole sentence.'),
    (r'unknown src|screenshot|title_card needs|distinct source footage|source too short', 'source_choice', 'Choose staged video that is long enough, from more than one original.'),
    (r'camera push|focal is|camera motion|screen_crop', 'framing', 'Use a legal camera move and crop for that kind of source.'),
    (r'speech overlays|message crop|branded opener as POV|activity-only', 'speech_or_screen_evidence', 'Show the original message or approved speech only.'),
    (r'branded house hook|house hook or title|punchline|capture order|narrative role|already on screen', 'shot_sequence', 'Open, order and close the shots as the format asks, using each moment once.'),
    (r'use 5-12|authored frame duration|empty authored|total length|is video; at least|house runtime|timeline duration', 'running_time_rule', 'Keep the number of shots and the running time inside the format.'),
    (r'generic callout', 'graphic_without_content', 'Give the callout a short label.'),
    (r'ambience_slot', 'room_tone', 'Use a slot marked as a room-tone candidate, or none.'),
    (r'^story\.', 'story_structure', 'Fill every story field.'),
    (r'editorial:', 'story_not_visible', 'Connect the pictures or words to the stated story.'),
    (r'return |choose a nonempty|field type', 'malformed_answer', 'Return the requested structure.'),
    (r'model (?:unavailable|request)|budget|unpriced', 'director_unavailable', 'Nothing to fix in the plan: no answer was received.'),
]]


def explain(problem):
    text = str(problem)
    shot = re.match(r'(?:shot|boundary) (\d+)', text, re.I)
    code = getattr(problem, 'code', None)
    fix = next((f for _, c, f in KNOWN if c == code), None)
    if code is None:
        code, fix = next(((c, f) for pattern, c, f in KNOWN if pattern.search(text)), ('unclassified', 'Read the message; this check has no code yet.'))
    row = dict(code=code, problem=text, fix=fix or 'Read the message.')
    if shot: row['where'] = shot[0].lower()
    row.update(getattr(problem, 'detail', {}))
    return row


def record(problems, stage, used=None):
    """One private row per rejected decision. used: what production did instead."""
    return [dict(explain(p), stage=stage, **(dict(used_instead=used) if used and 'used_instead' not in getattr(p, 'detail', {}) else {})) for p in problems]


def summary(rows):
    """Safe for the public log: fixed codes and counts."""
    return ' '.join(f'{code}={n}' for code, n in sorted(Counter(r['code'] for r in rows).items()))


def report(rows):
    if rows:
        print('Director decisions rejected: '+summary(rows), flush=True)
    return rows
