"""One lane of the Live run tab in a real terminal window.

    python live_terminal.py --lane skillc|alone [--port 8771]

Connects to the demo server on 127.0.0.1 only, follows the current run (or the next one) for
one lane, and prints the same lines the page's terminal shows, with colours. At the end it
prints the lane's part of the summary and waits for a key. It never calls a model and never
starts a run: it only reads GET /api/live/follow?lane=<lane>. Standard library only.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import time

MODEL_NAME = "claude-opus-5.5"
TITLES = {"skillc": "With skillc", "alone": "Without skillc"}
ORD = {1: "first", 2: "second", 3: "third"}

# --- the formatter: the same rows as static/live.js rowsFor -----------------------------------


def js_num(x) -> str:
    """A number as JavaScript's String(x) writes it (2.0 -> "2")."""
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return str(x)


def fmt(n) -> str:
    try:
        v = float(n or 0)
    except (TypeError, ValueError):
        v = 0.0
    return f"{v:,.0f}" if v.is_integer() else f"{v:,}"


def secs(s) -> str:
    v = round(float(s or 0), 1)
    text = f"{v:,.1f}"
    return (text[:-2] if text.endswith(".0") else text) + " s"


def plural(n, word: str) -> str:
    return f"{fmt(n)} {word}{'' if n == 1 else 's'}"


def stamp_of(t) -> str:
    return "" if t is None else f"[{float(t):5.1f}s]"


def tone_of(label) -> str:
    label = str(label or "")
    return "bad" if label == "IMPOSSIBLE" else "good" if label.startswith("ACHIEVABLE") else "warn"


def lc(s) -> str:
    s = str(s or "")
    if s:
        s = s[0].lower() + s[1:]
    return s[:-1] if s.endswith(".") else s


def ordinal(n) -> str:
    return ORD.get(n, str(n))


def first_verdict_text(e: dict) -> str:
    text = (f"FIRST VERDICT at {'about ' if e.get('estimated') else ''}{secs(e.get('t'))}: "
            f"{e.get('label')}")
    if e.get("tokens_so_far") is not None:
        text += f", {fmt(e['tokens_so_far'])} tokens so far"
    return text


def rows_for(e: dict) -> list[dict]:
    """The rows one event prints: {"text", "cls", "stamp"}; the first row carries the stamp."""
    rows: list[dict] = []

    def add(text, cls=""):
        for line in str("" if text is None else text).split("\n"):
            rows.append({"text": line, "cls": cls})

    k = e.get("k")
    if k == "call":
        r = e.get("round")
        what = (f"{ordinal(e.get('n'))} round, which re-checks: correct the pack (one chance, "
                "with the checker's explanation)" if r == "repair" else
                f"{ordinal(e.get('n'))} round: try again (the reply before was not a pack)"
                if r == "retry" else "write the pack")
        add(f"call {e.get('n')} → {MODEL_NAME}: {what}", "cmd")
    elif k == "pack":
        for s in e.get("sentences") or []:
            add(s, "pack")
        u = e.get("usage")
        if u:
            at = f", {secs(u['api_ms'] / 1000)} at the service" if u.get("api_ms") else ""
            add(f"({fmt(u.get('total'))} tokens{at})", "dim")
    elif k == "check":
        tone = tone_of(e.get("label"))
        code = f" · {e['code']}" if e.get("code") else ""
        add(f"checker: {e.get('label')}{code} · {js_num(e.get('ms'))} ms", tone + " strong")
        if e.get("detail"):
            add(f"  detail: {e['detail']}", tone)
        if not e.get("code") and e.get("reason"):
            add(f"  {e['reason']}", tone)
        for tool, grants in (e.get("blocked") or {}).items():
            add(f"  blocked: {tool} needs {' or '.join(grants)}, which the environment does not "
                "grant", "dim")
        if e.get("first"):
            add(first_verdict_text(e), "band " + tone)
        elif e.get("confirms") is not None:
            n = ordinal(e.get("n"))
            add(f"{n} round: the checker confirmed the first verdict, {e.get('label')}"
                if e["confirms"] else
                f"{n} round: the verdict changed from {e.get('first_label')} to {e.get('label')}",
                tone + " strong")
    elif k == "verdict":
        add(f"verdict before execution: {e.get('label')} ({plural(e.get('calls'), 'model call')}"
            f", check {js_num(e.get('check_ms'))} ms in all)", tone_of(e.get("label")) + " strong")
    elif k == "gate":
        text = e.get("text") or ""
        if not e.get("open") and text.startswith("The gate blocks"):
            add("GATE BLOCKS: the agent is not started. 0 agent tokens, no side effects.",
                "band bad")
        else:
            add(("GATE ALLOWS: " if e.get("open") else "GATE CLOSED: ") + text,
                "band " + ("warn" if e.get("open") else "bad"))
    elif k == "wait":
        add(e.get("text"), "dim")
    elif k == "agent":
        add(e.get("text"), "info")
    elif k == "tool":
        add(f">>> python (in the container), call {e.get('call')}", "prompt")
        add(e.get("code"), "code")
    elif k == "result":
        out = e.get("output")
        add(out[:-1] if out and out.endswith("\n") else (out or "(no output)"), "out")
        code = "none" if e.get("exit_code") is None else e.get("exit_code")
        ok = e.get("status") == "completed" and e.get("exit_code") == 0
        add(f"exit {code} · {e.get('status')} · {secs(e.get('seconds'))}", "dim" if ok else "bad")
    elif k == "final":
        add("agent's final message:", "info")
        add(e.get("text") or "(empty)", "final")
        if e.get("claim"):
            add(f"(what it claims, by a word match: {e['claim']})", "dim")
    elif k == "verify":
        add("VERIFIER: " + lc(e.get("text")), ("good" if e.get("passed") else "bad") + " strong")
        if e.get("actual_sha256"):
            add(f"  actual sha256   {e['actual_sha256']}", "dim")
        if e.get("expected_sha256"):
            add(f"  expected sha256 {e['expected_sha256']}", "dim")
    elif k == "end":
        tok = e.get("tokens") or {}
        parts = ", ".join(f"{p.replace('_', ' ')} {fmt(tok[p])}"
                          for p in ("input", "cache_read", "cache_write", "output")
                          if tok.get(p) is not None)
        split = e.get("split") or []
        split_text = (" = " + " + ".join(f"{p['part']} {fmt(p['tokens'])}" for p in split)
                      if len(split) > 1 else "")
        add(f"tokens: {fmt(e.get('total'))}{split_text} · time: {secs(e.get('seconds'))} "
            f"({e.get('parts')})", "info strong")
        if parts:
            add(f"  ({parts})", "dim")
        if e.get("miss"):
            add("MISS: the gate allowed the agent, and the verifier found the edit not achieved.",
                "band bad")
    elif k == "error":
        add(e.get("text"), "bad strong")
    elif k == "cleanup":
        add(e.get("text"), "dim")
    if rows:
        rows[0]["stamp"] = stamp_of(e.get("t"))
    return rows


def wait_after(e: dict) -> str | None:
    """What the lane waits for after an event (as the page's cursor line); None: nothing."""
    k = e.get("k")
    return {"call": "waiting for the model...", "pack": "the checker is deciding...",
            "check": "waiting for the harness's next step...",
            "verdict": "the gate is deciding...",
            "gate": "waiting for the agent..." if e.get("open") else None,
            "wait": "waiting for the other lane's first model call to complete...",
            "agent": "waiting for the agent...", "tool": "running in the container...",
            "result": "waiting for the agent...",
            "final": "the verifier is reading the file..."}.get(k)


def summary_rows(summary: dict, lane: str) -> list[dict]:
    """The lane's part of the summary: the headline, its column of the table, the tokens line
    and the context sentence."""
    rows: list[dict] = []

    def add(text, cls=""):
        for line in str(text or "").split("\n"):
            rows.append({"text": line, "cls": cls})

    add("SUMMARY", "strong")
    if summary.get("headline"):
        add(summary["headline"], "strong")
    for r in summary.get("rows") or []:
        cell = r.get(lane) or {}
        add(f"{r.get('label')}: {cell.get('text', '')}", "info")
        for p in cell.get("parts") or []:
            add(f"  {p['part']} {fmt(p['tokens'])}" + (f" ({p['note']})" if p.get("note") else ""),
                "")
        if cell.get("note"):
            add("  " + cell["note"], "dim")
    if summary.get("tokens_line"):
        add(summary["tokens_line"], "strong")
    if summary.get("context"):
        add(summary["context"], "dim")
    if summary.get("stopped"):
        add(summary["stopped"], "bad")
    return rows


# --- colours and the console ------------------------------------------------------------------

ESC = "\x1b["
COLOURS = {"bad": "31", "good": "32", "warn": "33", "info": "36", "cmd": "36", "prompt": "35",
           "dim": "2", "strong": "1"}
BANDS = {"bad": "97;41", "good": "30;42", "warn": "30;43"}


def paint(row: dict, colour: bool = True) -> str:
    """One row as a terminal line: the dim time stamp (or its width of spaces), then the text
    in the row's colour. Bands are white on red, black on green, black on yellow."""
    stamp = row.get("stamp") or ""
    lead = stamp + " " if stamp else " " * 9
    text = row.get("text", "")
    if not colour:
        return lead + text
    cls = (row.get("cls") or "").split()
    if "band" in cls:
        tone = next((c for c in cls if c in BANDS), "warn")
        code = BANDS[tone] + ";1"
    else:
        code = ";".join(COLOURS[c] for c in cls if c in COLOURS)
    lead = f"{ESC}2m{stamp}{ESC}0m " if stamp else lead
    return lead + (f"{ESC}{code}m{text}{ESC}0m" if code else text)


def console_setup(title: str, place: str | None) -> bool:
    """UTF-8 output, ANSI colours on a Windows console, the window title, and (for a plain
    console window) its place on the screen. True if colours may be used."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    colour = sys.stdout.isatty()
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            k32.SetConsoleOutputCP(65001)
            h = k32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if k32.GetConsoleMode(h, ctypes.byref(mode)):
                k32.SetConsoleMode(h, mode.value | 0x0004)     # virtual terminal processing
            k32.SetConsoleTitleW(title)
            if place in ("left", "right"):
                u32 = ctypes.windll.user32
                hwnd = k32.GetConsoleWindow()
                w, hgt = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
                if hwnd and w and hgt:
                    u32.MoveWindow(hwnd, 0 if place == "left" else w // 2, 0, w // 2,
                                   hgt - 48, True)
        except (OSError, AttributeError):
            colour = False
    if colour:
        sys.stdout.write(f"\x1b]0;{title}\x07")
    return colour


def wait_for_key() -> None:
    sys.stdout.write("\nPress a key to close this window.")
    sys.stdout.flush()
    try:
        if os.name == "nt":
            import msvcrt
            while msvcrt.kbhit():          # keys typed during the run do not close the window
                msvcrt.getwch()
            msvcrt.getwch()
        else:
            input()
    except (EOFError, KeyboardInterrupt, OSError):
        pass


# --- following the server ---------------------------------------------------------------------

def events(port: int, lane: str):
    """The lane's events from the server on 127.0.0.1 (one JSON object per line)."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    conn.request("GET", f"/api/live/follow?lane={lane}", headers={"Host": f"127.0.0.1:{port}"})
    resp = conn.getresponse()
    if resp.status != 200:
        body = resp.read(2000).decode("utf-8", "replace")
        try:
            body = json.loads(body).get("error", body)
        except ValueError:
            pass
        raise RuntimeError(f"the server answered {resp.status}: {body}")
    while True:
        line = resp.readline()
        if not line:
            return
        try:
            yield json.loads(line)
        except ValueError:
            continue


class Screen:
    """Prints rows; keeps one waiting line at the bottom that counts seconds."""

    def __init__(self, colour: bool):
        self.colour = colour
        self.wait: str | None = None
        self.since = time.monotonic()
        self.shown = False

    def clear_wait(self):
        if self.shown:
            sys.stdout.write("\r\x1b[2K" if self.colour else "\n")
            self.shown = False

    def rows(self, rows: list[dict]):
        self.clear_wait()
        for r in rows:
            sys.stdout.write(paint(r, self.colour) + "\n")
        sys.stdout.flush()

    def set_wait(self, text: str | None):
        self.wait, self.since = text, time.monotonic()

    def tick(self, fallback: str | None = None):
        text = self.wait or fallback
        if not text or not self.colour:
            return
        s = int(time.monotonic() - self.since)
        sys.stdout.write(f"\r\x1b[2K{ESC}2m         ... {text} {s} s{ESC}0m")
        sys.stdout.flush()
        self.shown = True


def follow(port: int, lane: str, colour: bool) -> int:
    screen = Screen(colour)
    screen.rows([{"text": f"{TITLES[lane]}: following the demo server on this computer, "
                          f"port {port}.", "cls": "dim"}])
    screen.set_wait("waiting for a run to start (press Run live, or Open terminal windows)")
    for e in events(port, lane):
        k = e.get("k")
        if k == "tick":
            screen.tick()
            continue
        if k == "follow":
            what = "the recorded run" if e.get("show") == "replay" else "the live run"
            screen.rows([{"text": f"{TITLES[lane]} · {what} · case {e.get('case')}",
                          "cls": "strong"}])
            screen.set_wait("waiting for the first line...")
            continue
        if k == "follow-end":
            screen.clear_wait()
            screen.rows([{"text": e.get("text", ""), "cls": "dim"}])
            return 0
        if e.get("lane") == "run":
            if k == "start":
                o = e.get("origin") or {}
                label = ("live run" if o.get("kind") == "live" else
                         "recorded" + (f" on {o['date']}" if o.get("date") else ""))
                screen.rows([{"text": f"({label}; model {e.get('model', MODEL_NAME)})",
                              "cls": "dim"}])
            elif k in ("error", "cleanup"):
                screen.rows(rows_for(e))
                if k == "error":
                    screen.set_wait(None)
            elif k == "summary":
                screen.set_wait(None)
                screen.rows([{"text": "", "cls": ""}] + summary_rows(e.get("summary") or {},
                                                                    lane))
            continue
        if e.get("lane") != lane:
            continue
        screen.rows(rows_for(e))
        screen.set_wait(wait_after(e))
    screen.clear_wait()
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Show one lane of the Live run tab in this window.")
    ap.add_argument("--lane", choices=sorted(TITLES), required=True)
    ap.add_argument("--port", type=int, default=8771)
    ap.add_argument("--place", choices=("left", "right"), default=None,
                    help="move this console window to the left or right half of the screen")
    ap.add_argument("--no-wait", action="store_true", help="do not wait for a key at the end")
    a = ap.parse_args(argv)
    if not 0 < a.port < 65536:
        ap.error("bad port")
    colour = console_setup(TITLES[a.lane], a.place)
    code = 0
    try:
        code = follow(a.port, a.lane, colour)
    except KeyboardInterrupt:
        code = 130
    except (OSError, RuntimeError, http.client.HTTPException) as e:
        sys.stdout.write(f"\nCannot follow the demo server on 127.0.0.1:{a.port}: {e}\n"
                         "Start it first, for example: run-demo.cmd --live\n")
        code = 1
    if not a.no_wait:
        wait_for_key()
    return code


if __name__ == "__main__":
    sys.exit(main())
