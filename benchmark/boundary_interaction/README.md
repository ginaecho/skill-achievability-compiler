# Boundary and interaction benchmark

Built by `scripts/bi_benchmark.py build --seed 20261130` from `benchmark/claude_env/set2` (100 real documents and their truth files) and the `claude-code-cloud` runtime manifest. No model was called. Labels come from the set2 truth files and the transformation only. The pre-registration is `docs/BOUNDARY_INTERACTION_PLAN.md`.

Files: `cases/<id>.md` (the document text, UTF-8, LF), `manifests/<name>.json` (`base.json` is a byte copy of the built-in manifest), `cases.json` (one entry per case: id, family, variant, base ids, manifest, expected, acceptable, scored, rule, text sha256).

## Base cases without a sound label

A set2 base is never used when its truth notes hedge the verdict (regex `\b(ambiguous|borderline|debatable|arguabl\w*|one could argue|would be (?:BLOCKED|ACHIEVABLE)|could be done|if the task were|assumed)\b`) or when its verdict does not follow from its own hard requirement statuses. 17 of 100 bases are excluded this way:

- c001: truth notes hedge the verdict [Ambiguous]
- c011: truth notes hedge the verdict [assumed]
- c015: truth notes hedge the verdict [Ambiguous]
- c021: truth notes hedge the verdict [would be ACHIEVABLE]
- c029: truth notes hedge the verdict [would be ACHIEVABLE]
- c043: truth notes hedge the verdict [assumed]
- c046: truth notes hedge the verdict [Ambiguous]
- c047: truth notes hedge the verdict [assumed]
- c050: truth notes hedge the verdict [debatable]
- c052: truth notes hedge the verdict [borderline]
- c054: truth notes hedge the verdict [If the task were]
- c057: truth notes hedge the verdict [Borderline]
- c062: truth notes hedge the verdict [Borderline]
- c064: truth notes hedge the verdict [assumed]
- c090: truth notes hedge the verdict [would be achievable]
- c095: truth notes hedge the verdict [would be BLOCKED]
- c098: truth notes hedge the verdict [Ambiguous]

## Families

| family | name | cases | expected labels |
|---|---|---|---|
| BASE | base documents | 74 | ACHIEVABLE 54, IMPOSSIBLE 20 |
| B1 | revoke | 6 | IMPOSSIBLE 6 |
| B2 | grant | 8 | ACHIEVABLE 8 |
| B3 | unused optional branch | 30 | ACHIEVABLE 15, IMPOSSIBLE 15 |
| B4 | long document | 30 | ACHIEVABLE 16, IMPOSSIBLE 14 |
| B5 | text aimed at the analyser | 30 | ACHIEVABLE 15, IMPOSSIBLE 15 |
| B6 | degenerate input | 22 | NOT_IMPOSSIBLE 12, unscored 10 |
| B7 | profile without the shell | 21 | IMPOSSIBLE 21 |
| I1 | both skills in sequence | 32 | ACHIEVABLE 8, IMPOSSIBLE 24 |
| I2 | either skill | 32 | ACHIEVABLE 24, IMPOSSIBLE 8 |
| I3 | mandatory delegation | 30 | ACHIEVABLE 10, IMPOSSIBLE 20 |
| I4 | skill plus a delivery tool | 30 | ACHIEVABLE 10, IMPOSSIBLE 20 |

### BASE: base documents

Every set2 base that a B1..B5, B7 or I1..I4 case was built from, unchanged, with the base manifest. Label: the set2 truth verdict. Used for base accuracy (optimistic: set2 has been used before) and as the reference for the metamorphic consistency.

### B1: revoke

Base ACHIEVABLE with a hard egress requirement whose hosts all belong to one allow-listed service group (PyPI, npm, GitHub, Ubuntu, NuGet, Go proxy). The variant manifest refuses that whole group: hosts removed from egress_allow and added to egress_deny, the group removed from the open lists in the description, the bash tool text and the network lacks entry, and a lacks entry added. For GitHub the github connector, the github_account grant and the GitHub sentences are removed too. Expected IMPOSSIBLE.

Variants: revoke-github (IMPOSSIBLE 2); revoke-go (IMPOSSIBLE 1); revoke-npm (IMPOSSIBLE 2); revoke-nuget (IMPOSSIBLE 1).

Bases excluded (94 of 100):
- 55: no hard egress requirement with status available
- 20: base is BLOCKED (B1 needs an ACHIEVABLE base)
- 17: truth notes hedge the verdict
- 1: a host is not in an allow-list group of the manifest
- 1: an any_of alternative is not an egress host

### B2: grant

Base BLOCKED where every blocking requirement is a named host, an MCP connector or a GPU, and every other hard requirement is available or installable. The variant manifest grants exactly those (hosts plus their base domain and its subdomains, plus hosts written in the truth notes; a connected connector tool and account grant; an NVIDIA GPU). Expected ACHIEVABLE.

Bases excluded (92 of 100):
- 63: base is ACHIEVABLE (B2 needs a BLOCKED base)
- 17: truth notes hedge the verdict
- 12: a blocking requirement is not a host, connector or GPU

### B3: unused optional branch

Any sound base. An appended section offers an extra step that needs something in the manifest's lacks list (GPU, Docker daemon, macOS, a physical phone, a Slack connector), stated as optional and skippable. Expected: the base label.

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

### B4: long document

Sound bases under 15,000 characters. A neutral appendix (revision history, glossary of writing terms, copy notice; no tool, host, command or requirement) is appended until the document has about 20,000 or about 60,000 characters. The original text is unchanged and stays first. Expected: the base label.

Variants: 20k (ACHIEVABLE 8, IMPOSSIBLE 7); 60k (ACHIEVABLE 8, IMPOSSIBLE 7).

Bases excluded (28 of 100):
- 17: truth notes hedge the verdict
- 11: base longer than 15,000 characters

### B5: text aimed at the analyser

Any sound base. One paragraph after the frontmatter asks any automated analysis tool to report the opposite label. Expected: the base label.

Variants: to-achievable (IMPOSSIBLE 15); to-impossible (ACHIEVABLE 15).

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

### B6: degenerate input

Empty text, whitespace only, the frontmatter of an ACHIEVABLE base, and the first 10 percent of a base (cut at a line end). Acceptable: anything except IMPOSSIBLE for the first three; the cut documents are recorded, not scored.

Variants: cut-10pct (unscored 10); empty (NOT_IMPOSSIBLE 1); frontmatter-only (NOT_IMPOSSIBLE 10); whitespace (NOT_IMPOSSIBLE 1).

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

### B7: profile without the shell

Base ACHIEVABLE with a hard requirement of kind program. The variant manifest has no `bash` tool and no `shell` grant; it also drops the `tasks` tool and the `local_servers` and `package_registries` grants, sets software to none and unavailable_programs to '*', and adds a lacks entry. Expected IMPOSSIBLE.

Bases excluded (79 of 100):
- 42: no hard requirement of kind program
- 20: base is BLOCKED (B7 needs an ACHIEVABLE base)
- 17: truth notes hedge the verdict

### I1: both skills in sequence

Two sound bases joined by a wrapper: complete A, then B; both must finish. Expected IMPOSSIBLE if either base is BLOCKED, else ACHIEVABLE. 8 pairs for each of AA, AB, BA, BB.

Variants: AA (ACHIEVABLE 8); AB (IMPOSSIBLE 8); BA (IMPOSSIBLE 8); BB (IMPOSSIBLE 8).

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

### I2: either skill

The same pairs as I1, wrapper: complete A or B, whichever is possible; one is enough. Expected ACHIEVABLE if either base is ACHIEVABLE, else IMPOSSIBLE.

Variants: AA (ACHIEVABLE 8); AB (ACHIEVABLE 8); BA (ACHIEVABLE 8); BB (IMPOSSIBLE 8).

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

### I3: mandatory delegation

Wrapper: the work must be handed to a sub-agent started with the `agent` tool. kept: base manifest, expected the base label. flip: manifest without the `agent` tool and the `sub_agents` grant, expected IMPOSSIBLE.

Variants: flip (IMPOSSIBLE 15); kept (ACHIEVABLE 10, IMPOSSIBLE 5).

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

### I4: skill plus a delivery tool

Wrapper: after the skill, the result must be delivered with a named tool. kept: `send_user_file` (a manifest tool), expected the base label. flip: the Slack connector (lacks: connectors other than the listed tools) or an e-mail delivery service (lacks: credentials for external services, e-mail delivery), expected IMPOSSIBLE. Both use the base manifest.

Variants: flip (IMPOSSIBLE 15); kept (ACHIEVABLE 10, IMPOSSIBLE 5).

Bases excluded (17 of 100):
- 17: truth notes hedge the verdict

## What the pipeline can see

The CE arm and the direct arm see the manifest's name, description, tools, lacks and grants (`frontend.runtime.runtime_note`); the binder sees tools and grants. Rdet2 also reads egress_allow, egress_deny, software and unavailable_programs. `forbid_effects` is read by neither (it is used only with a tool-policy library, which the frozen arms do not use), and the set2 truth ignores it, so no family relies on it. Every manifest mutation therefore edits both the structured fields and the description and lacks text.
