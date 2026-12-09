#!/usr/bin/env python3
"""CI checker for SRT captions against fixed declared adult numeric limits.

Usage: python3 check_captions.py FILE.srt

Prints one JSON object to stdout. Exits 1 if any cue fails, 0 otherwise
(including an empty file), 2 on usage or read errors.

Numeric checks only: this does not certify style, accessibility, audio
synchronisation or acceptance by any platform or broadcaster.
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

STAMP = r"(\d{2,}):(\d{2}):(\d{2}),(\d{3})"
TIMING = re.compile(STAMP + r"[ \t]*-->[ \t]*" + STAMP)
TAGS = re.compile(r"<[^>]+>|\{\\[^}]*\}")


def to_ms(h, m, s, ms):
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(ms)


def read_cues(path):
    with open(path, "rb") as fh:
        text = fh.read().decode("utf-8-sig")
    text = text.replace("\r\n", "\n")
    cues = []
    for block in re.split(r"\n[ \t]*\n", text):
        lines = block.strip("\n").split("\n")
        # Skip leading blank lines; allow an optional identifier line.
        while lines and not lines[0].strip():
            lines.pop(0)
        for i, line in enumerate(lines[:3]):
            m = TIMING.search(line)
            if m:
                g = m.groups()
                body = [TAGS.sub("", t).rstrip() for t in lines[i + 1:]]
                cues.append((to_ms(*g[:4]), to_ms(*g[4:]),
                             [t for t in body if t.strip()]))
                break
    return cues


def check(cues):
    out = []
    for n, (start, end, lines) in enumerate(cues):
        dur = end - start
        lengths = [len(t) for t in lines]
        chars = sum(lengths)
        issues = set()
        # chars / (dur/1000) > MAX_CPS, in integers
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
            # gap/1000 * FPS < MIN_GAP_FRAMES, in integers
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
    return out


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("usage: check_captions.py FILE.srt\n")
        return 2
    try:
        cues = read_cues(argv[1])
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write("error: cannot read %s: %s\n" % (argv[1], exc))
        return 2
    results = check(cues)
    failed = sum(1 for c in results if c["issues"])
    report = {
        "standard": STANDARD,
        "fps": FPS,
        "total": len(results),
        "passed": len(results) - failed,
        "failed": failed,
        "cues": results,
    }
    sys.stdout.write(json.dumps(report, ensure_ascii=False) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
