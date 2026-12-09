#!/usr/bin/env python3
"""CI checker for SRT captions against fixed declared adult numeric limits.

Usage: python3 check_captions.py FILE.srt

Prints one JSON object to stdout. Exit 0 when every cue passes (or the file
has no cues), 1 when any cue fails, 2 on usage or read errors.
Numeric limits only: no style, accessibility, sync or acceptance review.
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

_TS = r"([0-9]{2,}):([0-9]{2}):([0-9]{2}),([0-9]{3})"
TIMING = re.compile(r"^[ \t]*" + _TS + r"[ \t]*-->[ \t]*" + _TS + r"(?![0-9])")
TAGS = re.compile(r"<[^>]+>|\{\\[^}]*\}")
BLANK = re.compile(r"\n[ \t]*\n")


def to_ms(h, m, s, ms):
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def read_cues(text):
    """Yield (start_ms, end_ms, displayed_lines) for each cue block."""
    text = text.replace("\r\n", "\n")
    for block in BLANK.split(text):
        lines = block.strip("\n").split("\n")
        # The timing line is the first line, or follows a cue identifier.
        for i, line in enumerate(lines[:2]):
            m = TIMING.match(line)
            if m:
                g = m.groups()
                body = [TAGS.sub("", t).rstrip() for t in lines[i + 1:]]
                yield to_ms(*g[:4]), to_ms(*g[4:]), [t for t in body if t]
                break


def check(text):
    cues = list(read_cues(text))
    out = []
    for n, (start, end, lines) in enumerate(cues):
        dur = end - start
        lengths = [len(t) for t in lines]
        chars = sum(lengths)
        issues = set()
        # chars / (dur/1000) > 20  <=>  chars * 1000 > 20 * dur
        if dur > 0 and chars * 1000 > MAX_CPS * dur:
            issues.add("cps")
        if any(length > MAX_CPL for length in lengths):
            issues.add("line_length")
        if len(lines) > MAX_LINES:
            issues.add("line_count")
        # dur/1000 < 5/6  <=>  dur * 6 < 5 * 1000
        if dur * MIN_DUR_DEN < MIN_DUR_NUM * 1000 or dur > MAX_DUR_MS:
            issues.add("duration")
        if n + 1 < len(cues):
            gap = cues[n + 1][0] - end
            if gap < 0:
                issues.add("overlap")
            # gap/1000 * fps < 2  <=>  gap * fps < 2 * 1000
            elif gap * FPS < MIN_GAP_FRAMES * 1000:
                issues.add("gap")
        out.append({
            "cue": n + 1,
            "start_ms": start,
            "end_ms": end,
            "characters": chars,
            "line_lengths": lengths,
            "issues": sorted(issues),
        })
    failed = sum(1 for c in out if c["issues"])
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
        with open(argv[1], "rb") as fh:
            text = fh.read().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write("error: cannot read %s: %s\n" % (argv[1], exc))
        return 2
    report = check(text)
    sys.stdout.write(json.dumps(report) + "\n")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
