"""demo/skillc-check-and-monitor: the Rules and Theorems acts (static/formal.js, static/formal.css).

Static checks on the two files, read as text. Nothing is run, fetched or rendered.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "demo" / "skillc-check-and-monitor" / "static"
JS_PATH = STATIC / "formal.js"
CSS_PATH = STATIC / "formal.css"


@pytest.fixture(scope="module")
def js() -> str:
    return JS_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def css() -> str:
    return CSS_PATH.read_text(encoding="utf-8")


def test_the_files_exist():
    assert JS_PATH.is_file() and JS_PATH.stat().st_size > 0
    assert CSS_PATH.is_file() and CSS_PATH.stat().st_size > 0


def test_the_api_is_defined(js):
    assert re.search(r"window\.SkillcFormal\s*=\s*\{\s*show\s*\}", js)
    assert re.search(r"function show\(which\)", js)
    for root in ("rules-root", "theorems-root", "act-rules", "act-theorems"):
        assert f'"{root}"' in js
    # a missing root is ignored, and a second call keeps what is there
    assert "if (!root) return;" in js and "done[which]" in js


RULE_IDS = ["rule-world-act", "rule-g-act-e", "rule-t-act", "rule-reach-step", "rule-reach-goal", "rule-ach"]
RESULT_IDS = [f"thm-{i}" for i in range(1, 7)] + [f"lem-{i}" for i in range(1, 6)] + ["prop-1", "prop-2", "cor-1"]


@pytest.mark.parametrize("anchor", RULE_IDS + RESULT_IDS)
def test_every_anchor_other_acts_link_to_is_present(js, anchor):
    assert f'"{anchor}"' in js


def test_every_rule_id_is_lower_case_with_hyphens(js):
    ids = re.findall(r'id: "(rule-[^"]+)"', js)
    assert len(ids) >= 19 and len(ids) == len(set(ids))
    assert all(re.fullmatch(r"rule-[a-z0-9]+(-[a-z0-9]+)*", i) for i in ids)


RESULTS = {
    "lem-1": ("Lemma 1", "Transport"),
    "lem-2": ("Lemma 2", "Reachability monotonicity"),
    "thm-1": ("Theorem 1", "Refutation soundness"),
    "lem-3": ("Lemma 3", "Symbolic abstraction"),
    "thm-2": ("Theorem 2", "Tolerance soundness"),
    "thm-3": ("Theorem 3", "Capability monotonicity"),
    "lem-4": ("Lemma 4", "Residual capability"),
    "lem-5": ("Lemma 5", "Participant agreement"),
    "thm-4": ("Theorem 4", "Subject reduction"),
    "thm-5": ("Theorem 5", "Session fidelity"),
    "prop-1": ("Proposition 1", "Incompleteness"),
    "thm-6": ("Theorem 6", "Termination"),
    "prop-2": ("Proposition 2", "Undecidability"),
    "cor-1": ("Corollary 1", "Partition of obligations"),
}


def test_all_fourteen_results_are_present_with_their_names_in_appendix_order(js):
    positions = []
    for rid, (kind, name) in RESULTS.items():
        m = re.search(r'id: "%s",[^\n]*kind: "%s", name: "%s"' % (re.escape(rid), re.escape(kind), re.escape(name)), js)
        assert m, (rid, kind, name)
        positions.append(m.start())
    assert positions == sorted(positions)


def test_the_setup_has_two_examples_of_three_steps(js):
    assert 'label: "Achievable"' in js
    assert 'label: "Impossible, rejected by the checker"' in js
    assert "const N = 3;" in js and "`Step ${f} of ${N}`" in js
    assert js.count('tools: ["search", "hold", "pay"]') == 2
    assert "blockedAt: 3" in js and "samples: [300, 420, 800]" in js
    assert '"REJECTED"' in js and '"IMPOSSIBLE"' in js
    assert "Frame " not in js


def _visuals_keys(js):
    block = js[js.index("const VISUALS = {"):js.index("the API */")]
    return set(re.findall(r"^    (\w+): \(\) =>", block, re.M))


@pytest.mark.parametrize("rid", RESULT_IDS)
def test_every_result_has_its_own_visual(js, rid):
    block = js[js.index(f'id: "{rid}", short:'):]
    block = block[:block.index("formal: [")]
    m = re.search(r'visual: "(\w+)"', block)
    assert m, rid
    assert m.group(1) != "setupLink", rid
    assert m.group(1) in _visuals_keys(js), (rid, m.group(1))


def test_the_visuals_are_distinct(js):
    keys = re.findall(r'id: "(?:thm|lem|prop|cor)-\d", short:[^\n]*\n(?:(?!      formal: \[).*\n)*?      visual: "(\w+)"', js)
    assert len(keys) == 14 and len(set(keys)) == 14


def test_the_six_figure_2_rules_have_instances(js):
    for rid in RULE_IDS:
        block = js[js.index(f'id: "{rid}"'):]
        block = block[:block.index("thms:")]
        assert "fig: true" in block and "inst: [" in block, rid


def test_no_url_and_no_external_resource(js, css):
    for text in (js, css):
        assert "http" not in text.lower()
        assert "://" not in text
        assert not re.search(r"@import|url\(\s*['\"]?(?!#)", text)   # only url(#marker) references
        assert not re.search(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|importScripts|sendBeacon)\b", text)
        assert not re.search(r"\w+@\w+\.\w{2,}", text.replace("@agent", "").replace("@booker", ""))


def test_no_html_string_is_parsed_into_the_page(js):
    # the DOM is built node by node; the only parsed markup is two empty tags read for namespaces
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js
    assert "document.write" not in js and "eval(" not in js and "new Function" not in js
    parses = re.findall(r"parseFromString\(([^)]*)\)", js)
    assert parses == ['"<math></math><svg></svg>", "text/html"']
    # no input from outside the file reaches the page: no location, storage or messages
    assert not re.search(r"\b(location|localStorage|sessionStorage|postMessage|document\.cookie)\b", js)


def test_the_page_theme_motion_and_keyboard_are_respected(js, css):
    for var in ("--accent", "--card", "--line", "--text", "--muted", "--ok", "--bad"):
        assert f"var({var}" in css
    assert "prefers-reduced-motion" in css and "prefers-reduced-motion" in js
    assert 'data-theme="dark"' in css
    assert ":focus-visible" in css
    assert 'tabindex: "0"' in js and '"Enter"' in js           # the map nodes take the keyboard
    assert "SkillcDemo" in js and 'typeof D.goto === "function"' in js


def test_the_css_is_scoped_to_the_two_acts(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    selectors = re.findall(r"(?:^|})\s*([^{}@]+)\{", css)
    for sel in selectors:
        for part in sel.split(","):
            part = part.strip()
            if not part or part.startswith(("from", "to")) or part[0].isdigit():
                continue
            assert ".fm" in part, part
