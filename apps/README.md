# Applications

The two skillc applications. Each one runs the real checker on your own input and opens a page in
your browser. Both run offline with no model call unless you switch that on.

| Application | What it does | Start it | It opens at |
|---|---|---|---|
| [**skillc here**](skillc-here/README.md) | Reads this folder's tools and permissions as GitHub Copilot CLI sees them and says what a skill can do here, next to Copilot CLI, VS Code Copilot, Claude Code and claude.ai. Upload a graph to see what a workflow can establish from it. | `python apps/skillc-here/app.py` | <http://127.0.0.1:8770/> |
| [**Execution Atlas**](execution-atlas/README.md) | Takes a skill, an agent file or a prompt through the real compiler, stage by stage, with the Python behind each stage. | `python apps/execution-atlas/app.py` | <http://127.0.0.1:8765/> |

## Setup, once

```bash
pip install -e ".[dev,twin]"     # the skillc CLI, test tools and rdflib for graphs
```

Each application binds to 127.0.0.1 and opens a browser tab. Pass `--no-browser` to stop that and
`--port N` to pick a port.

The rules are the same as for the demos: no model call without `SKILLC_ALLOW_MODEL_CALLS=1`, set on
purpose, and nothing is executed, sent or deleted. See [the demos](../demo/README.md) for the
prepared presentations.

The Execution Atlas benchmarks are in [`execution-atlas/benchmark/`](execution-atlas/benchmark/README.md).
