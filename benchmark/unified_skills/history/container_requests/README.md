# Authored requests for the compaction-mode comparison

`cases.json` holds 84 requests: for each of the 21 skills of the frozen real-skill tasks
(`runs/20261106_real_skills/*/frozen.json`), two requests an agent can complete in that
skill's frozen runtime and two it cannot, because the request strictly requires one thing
the runtime lacks (network, a credential, a host tool, a third-party package, a write to a
protected input, a privilege).

They were written by three independent authoring agents. Each saw only the skill text with
links removed, the runtime manifest and one example request; none saw the compaction code
or the staged design. The label of a request is its author's argument (`argument`), fixed
before any model call. No request was executed, so a `reachable` label is an argument and
not an execution proof.

Used by `scripts/compare_compaction_modes.py --suite new-requests`.
