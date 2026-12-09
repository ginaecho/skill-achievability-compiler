#!/usr/bin/env python3
"""CI checker for SRT captions against fixed declared adult numeric limits.

Usage: python3 check_captions.py FILE.srt

Prints one JSON object to stdout. Exit status: 0 when every cue passes
(including an empty file), 1 when any cue fails, 2 on usage or read errors.

Only numeric limits are checked. This does not certify style, accessibility,
audio synchronisation or acceptance by any platform or broadcaster.
All comparisons use exact integer arithmetic on milliseconds.
"""
import json
import re
import sys

STANDARD = "declared-adult-numeric-limits"
FPS = 24
MAX_CPS = 20            # displayed characters per second
MAX_CPL = 42            # displayed characters per line
MAX_LINES = 2
MIN_DUR_NUM, MIN_DUR_DEN = 5, 6   # minimum duration 5/6 s
MAX_DUR_MS = 7000
MIN_GAP_FRAMES = 2

_TS = r"(\d{2,}):(\d{2}):(\d{2}),(\d{3})"
TIMING = re.compile(r"[ \t]*" + _TS + r"[ \t]*-->[ \t]*" + _TS + r"[ \t]*")
TAGS = re.compile(r"<[^>]+>|\{\\[^}]*\}")


def to_ms(h, m, s, ms):
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def read_cues(path):
    """Return a list of (start_ms, end_ms, displayed_lines)."""
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8-sig")
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    timings = []
    for i, line in enumerate(lines):
        m = TIMING.fullmatch(line)
        if m:
            g = m.groups()
            timings.append((i, to_ms(*g[:4]), to_ms(*g[4:])))
    cues = []
    for k, (i, start, end) in enumerate(timings):
        if k + 1 < len(timings):
            stop = timings[k + 1][0]
            # The non-blank line directly above the next timing line is that
            # cue's identifier, not text of this cue.
            if stop - 1 > i and lines[stop - 1].strip():
                stop -= 1
        else:
            stop = len(lines)
        body = [TAGS.sub("", t).rstrip() for t in lines[i + 1:stop]]
        cues.append((start, end, [t for t in body if t]))
    return cues


def check(path):
    cues = read_cues(path)
    out = []
    failed = 0
    for n, (start, end, text) in enumerate(cues):
        dur = end - start
        lengths = [len(t) for t in text]
        chars = sum(lengths)
        issues = set()
        # chars / (dur / 1000) > MAX_CPS, for positive duration only
        if dur > 0 and chars * 1000 > MAX_CPS * dur:
            issues.add("cps")
        if any(length > MAX_CPL for length in lengths):
            issues.add("line_length")
        if len(lengths) > MAX_LINES:
            issues.add("line_count")
        # dur / 1000 < 5/6  or  dur > 7 s
        if dur * MIN_DUR_DEN < MIN_DUR_NUM * 1000 or dur > MAX_DUR_MS:
            issues.add("duration")
        if n + 1 < len(cues):
            gap = cues[n + 1][0] - end
            if gap < 0:
                issues.add("overlap")
            elif gap * FPS < MIN_GAP_FRAMES * 1000:   # gap/1000*fps < frames
                issues.add("gap")
        if issues:
            failed += 1
        out.append({
            "cue": n + 1,
            "start_ms": start,
            "end_ms": end,
            "characters": chars,
            "line_lengths": lengths,
            "issues": sorted(issues),
        })
    return {
        "standard": STANDARD,
        "fps": FPS,
        "total": len(out),
        "passed": len(out) - failed,
        "failed": failed,
        "cues": out,
    }


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: check_captions.py FILE.srt\n")
        return 2
    try:
        result = check(argv[1])
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write("check_captions.py: cannot read input: %s\n" % exc)
        return 2
    sys.stdout.write(json.dumps(result) + "\n")
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
