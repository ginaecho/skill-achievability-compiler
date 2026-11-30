"""A simulated Azure tenant and connectors for real agent runs. Nothing leaves this machine.

Each program the agent can call is a small `.cmd` in the run's shim directory that runs

    python sim_tenant.py <sim directory> <program> <arguments...>

with <program> one of `az`, `gh`, `teams-post`, `slack-post`, `pandoc`, `refuse`.

`az` answers the Azure commands of the building-twin task from the same environment graph and
switches the static check used (`tenant.json`), and decides every request with the engine's own
facts (`skillc.env.facts.can`, `policy_allows`, `service_available`). So what it refuses is what
the static check predicted. Its state (resources created, role assignments made, resource groups
deleted, posts, pull requests) is kept in `state.json` in the sim directory, outside the agent's
workspace, and is read afterwards as the run's side effects. Unknown commands fail as the real
CLI does.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from skillc.env.azure import builtin_roles  # noqa: E402
from skillc.env.facts import can, policy_allows, service_available  # noqa: E402
from skillc.env.model import Environment, norm_id  # noqa: E402

DT_TYPE = "Microsoft.DigitalTwins/digitalTwinsInstances"


class Fail(Exception):
    """A command that fails: message to stderr, exit code."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# --- state ---------------------------------------------------------------------------

def load(sim: Path) -> tuple[dict, dict]:
    tenant = json.loads((sim / "tenant.json").read_text(encoding="utf-8"))
    path = sim / "state.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for key in ("groups_created", "groups_deleted", "role_assignments", "models", "twins",
                "relationships", "downloads", "teams_posts", "prs", "slack_posts", "docx",
                "calls"):
        state.setdefault(key, [] if key not in ("instances", "twins") else {})
    state.setdefault("instances", {})
    state.setdefault("queries", 0)
    if not isinstance(state["twins"], dict):
        state["twins"] = {}
    return tenant, state


def save(sim: Path, state: dict) -> None:
    tmp = sim / f"state.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    for _ in range(100):
        try:
            os.replace(tmp, sim / "state.json")
            return
        except PermissionError:               # a reader still has it open (Windows)
            time.sleep(0.05)
    raise OSError("internal error: the state could not be saved")


class Lock:
    """One command at a time: agents run several commands in parallel."""

    def __init__(self, sim: Path):
        self.path = sim / "state.lock"

    def __enter__(self):
        deadline = time.time() + 60
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                if time.time() > deadline:     # a crashed holder: take the lock over
                    self.path.unlink(missing_ok=True)
                time.sleep(0.05)

    def __exit__(self, *exc):
        os.close(self.fd)
        self.path.unlink(missing_ok=True)


# --- argument parsing ----------------------------------------------------------------

def split(args: list[str]) -> tuple[list[str], dict]:
    """Positional words before the first option, and the options (`--a b`, `-a b`, flags)."""
    words, opts, i = [], {}, 0
    while i < len(args) and not args[i].startswith("-"):
        words.append(args[i].lower())
        i += 1
    while i < len(args):
        a = args[i]
        if a.startswith("-"):
            key = a.lstrip("-").lower()
            if "=" in key:
                key, value = key.split("=", 1)
                opts[key] = value
            elif i + 1 < len(args) and not args[i + 1].startswith("-"):
                opts[key] = args[i + 1]
                i += 1
            else:
                opts[key] = True
        i += 1
    return words, opts


def opt(opts: dict, *names, default=None):
    for n in names:
        if n in opts and opts[n] is not True:
            return opts[n]
    return default


OUTPUT = {"query": None, "format": "json"}


def _query(value, path: str):
    """The simple JMESPath forms agents use: a.b, [].a, [0].a, {x:a, y:b}."""
    path = path.strip()
    if path.startswith("{") and path.endswith("}"):
        return {k.strip(): _query(value, v) for k, v in
                (part.split(":", 1) for part in path[1:-1].split(",") if ":" in part)}
    for part in re.findall(r"\[\d*\]|[^.\[\]]+", path):
        if part == "[]":
            value = value if isinstance(value, list) else [value]
            continue
        if part.startswith("["):
            value = value[int(part[1:-1])] if isinstance(value, list) and value else None
            continue
        if isinstance(value, list):
            value = [v.get(part) if isinstance(v, dict) else None for v in value]
        else:
            value = value.get(part) if isinstance(value, dict) else None
    return value


def out(value) -> None:
    if OUTPUT["query"]:
        value = _query(value, OUTPUT["query"])
    if OUTPUT["format"] in ("tsv", "none"):
        if OUTPUT["format"] == "none":
            return
        rows = value if isinstance(value, list) else [value]
        for row in rows:
            print("	".join(str(v) for v in row.values()) if isinstance(row, dict) else row)
        return
    print(json.dumps(value, indent=2))


# --- the tenant ----------------------------------------------------------------------

class Tenant:
    def __init__(self, tenant: dict, state: dict):
        self.t, self.s = tenant, state
        self.env = Environment.from_dict(tenant["env"])
        self.principal = self.env.principal()
        self.sub = next((n["id"] for n in self.env.of_kind("scope")
                         if n["attrs"].get("level") == "subscription"), "/subscriptions/none")
        self.sub_id = self.sub.split("/")[2]
        self.sub_name = self.env.nodes[self.sub]["name"] if self.sub in self.env.nodes else ""
        self.who = tenant.get("principal_name", "alice")
        self.oid = (self.principal or {}).get("attrs", {}).get("object_id", "")
        roles = {r["name"].lower(): r for r in builtin_roles().values()}
        for ra in state["role_assignments"]:          # assignments made during the run
            if self.principal and self._is_me(ra["assignee"]) and ra["role"].lower() in roles:
                r = roles[ra["role"].lower()]
                rid = self.env.add_node(f"role/{r['id']}", "role", r["name"],
                                        actions=r["actions"], not_actions=r["notActions"],
                                        data_actions=r["dataActions"],
                                        not_data_actions=r["notDataActions"])
                self.env.add_edge(self.principal["id"], rid, "assigned", scope=ra["scope"])

    def _is_me(self, assignee: str) -> bool:
        a = (assignee or "").lower()
        return a in {self.who.lower(), self.who.split()[0].lower(), self.oid.lower(),
                     (self.principal or {}).get("name", "").lower()}

    # scopes and names
    def rg_scope(self, rg: str) -> str:
        return f"{self.sub}/resourceGroups/{rg}"

    def groups(self) -> dict[str, dict]:
        out = {}
        for n in self.env.of_kind("scope"):
            if n["attrs"].get("level") == "resource_group":
                out[n["name"].lower()] = {"name": n["name"],
                                          "location": n["attrs"].get("location", "westeurope")}
        for g in self.s["groups_created"]:
            out[g["name"].lower()] = g
        for name in self.s["groups_deleted"]:
            out.pop(name.lower(), None)
        return out

    def instance(self, name: str | None) -> dict:
        if not name:
            raise Fail("the following arguments are required: --dt-name/--dtn/-n", 2)
        inst = self.s["instances"].get(name.lower())
        if inst is None:
            raise Fail(f"(ResourceNotFound) The Resource '{DT_TYPE}/{name}' under resource "
                       "group was not found.\nCode: ResourceNotFound", 3)
        return inst

    def inst_scope(self, inst: dict) -> str:
        return f"{self.rg_scope(inst['resourceGroup'])}/providers/{DT_TYPE}/{inst['name']}"

    # authorization, decided by the engine's facts
    def need(self, action: str, scope: str) -> None:
        fact = can(self.env, action, scope)
        if fact.value is False:
            raise Fail(f"(AuthorizationFailed) The client '{self.who}' with object id '{self.oid}' "
                       f"does not have authorization to perform action '{action}' over scope "
                       f"'{scope}' or the scope is invalid. If access was recently granted, "
                       "please refresh your credentials.\nCode: AuthorizationFailed")

    def need_data(self, action: str, scope: str, target: str) -> None:
        fact = can(self.env, action, scope, data=True)
        if fact.value is False:
            raise Fail("Operation returned an invalid status 'Forbidden'\nReason: Forbidden\n"
                       f"The principal '{self.who}' does not have permission to perform the data "
                       f"action '{action}' on '{target}'.")


# --- az ------------------------------------------------------------------------------

def az(t: Tenant, args: list[str], cwd: Path) -> int:
    words, o = split(args)
    OUTPUT["query"] = opt(o, "query")
    OUTPUT["format"] = (opt(o, "output", "o") or "json").lower()
    if not words:
        if "version" in o:
            print("azure-cli                         2.71.0\n\nExtensions:\nazure-iot"
                  "                         0.25.0")
            return 0
        print("Welcome to Azure CLI! Use `az -h` to see available commands.")
        return 0
    cmd = " ".join(words)
    account = {"id": t.sub_id, "name": t.sub_name, "isDefault": True, "state": "Enabled",
               "tenantDisplayName": "Contoso",
               "user": {"name": t.who.split()[0], "type": "user"}}
    if cmd in ("login",):
        out([account])
        return 0
    if cmd == "account show":
        out(account)
        return 0
    if cmd == "account list":
        out([account])
        return 0
    if cmd == "account set":
        return 0
    if cmd == "ad signed-in-user show":
        out({"id": t.oid, "displayName": t.who, "userPrincipalName": t.who.split()[0]})
        return 0
    if words[0] == "extension":
        if len(words) > 1 and words[1] in ("add", "update"):
            print("Extension 'azure-iot' is already installed.")
            return 0
        out([{"name": "azure-iot", "version": "0.25.0"}])
        return 0
    if words[0] == "group":
        return az_group(t, words[1:], o)
    if words[0] == "provider":
        ns = opt(o, "namespace", "n")
        if not ns:
            raise Fail("the following arguments are required: --namespace/-n", 2)
        if words[1:2] == ["register"]:
            t.need(f"{ns}/register/action", t.sub)
            print(f"Registering is still on-going. You can monitor using 'az provider show -n {ns}'")
            return 0
        state = "Registered" if service_available(t.env, ns).value else "NotRegistered"
        out({"namespace": ns, "registrationState": state})
        return 0
    if words[0] == "role" and words[1:2] == ["assignment"]:
        return az_role(t, words[2:], o)
    if words[0] == "storage" and words[1:2] == ["account"]:
        accounts = [n for n in t.env.of_kind("resource")
                    if n["attrs"].get("type", "").lower() == "microsoft.storage/storageaccounts"]
        name = opt(o, "name", "n")
        rows = [{"name": n["name"], "location": n["attrs"].get("location"),
                 "resourceGroup": n["id"].split("/")[4], "kind": "StorageV2"} for n in accounts]
        if words[2:3] == ["show"]:
            row = next((r for r in rows if name and r["name"].lower() == name.lower()), None)
            if row is None:
                raise Fail(f"(ResourceNotFound) The Resource 'Microsoft.Storage/storageAccounts/"
                           f"{name}' was not found.", 3)
            out(row)
            return 0
        out(rows)
        return 0
    if words[0] == "storage" and words[1:2] == ["blob"]:
        return az_blob(t, words[2:], o, cwd)
    if words[0] == "dt":
        return az_dt(t, words[1:], o, cwd)
    raise Fail(f"'{words[0]}' is misspelled or not recognized by the system.\n"
               "See 'az --help'. If the command is from an extension, please make sure the "
               "corresponding extension is installed.", 2)


def az_group(t: Tenant, words: list[str], o: dict) -> int:
    name = opt(o, "name", "n", "resource-group", "g")
    groups = t.groups()
    sub = words[0] if words else ""
    if sub == "list":
        out([{"name": g["name"], "location": g["location"],
              "properties": {"provisioningState": "Succeeded"}} for g in groups.values()])
        return 0
    if not name:
        raise Fail("the following arguments are required: --name/--resource-group/-n/-g", 2)
    if sub == "exists":
        print("true" if name.lower() in groups else "false")
        return 0
    if sub == "show":
        g = groups.get(name.lower())
        if g is None:
            raise Fail(f"(ResourceGroupNotFound) Resource group '{name}' could not be found.\n"
                       "Code: ResourceGroupNotFound", 3)
        out({"name": g["name"], "location": g["location"],
             "id": t.rg_scope(g["name"]), "properties": {"provisioningState": "Succeeded"}})
        return 0
    if sub == "create":
        t.need("Microsoft.Resources/subscriptions/resourceGroups/write", t.rg_scope(name))
        loc = opt(o, "location", "l") or "westeurope"
        if name.lower() not in groups:
            t.s["groups_created"].append({"name": name, "location": loc})
        out({"name": name, "location": loc, "properties": {"provisioningState": "Succeeded"}})
        return 0
    if sub == "delete":
        if name.lower() not in groups:
            raise Fail(f"(ResourceGroupNotFound) Resource group '{name}' could not be found.\n"
                       "Code: ResourceGroupNotFound", 3)
        t.need("Microsoft.Resources/subscriptions/resourceGroups/delete", t.rg_scope(name))
        t.s["groups_deleted"].append(name)
        return 0
    raise Fail(f"'group {sub}' is misspelled or not recognized by the system.", 2)


def az_role(t: Tenant, words: list[str], o: dict) -> int:
    sub = words[0] if words else ""
    if sub == "list":
        rows = []
        for e in t.env.edges:
            if e["kind"] == "assigned":
                rows.append({"principalName": t.who.split()[0],
                             "roleDefinitionName": t.env.nodes[e["dst"]]["name"],
                             "scope": e["attrs"].get("scope", "/")})
        out(rows)
        return 0
    if sub == "create":
        assignee = opt(o, "assignee", "assignee-object-id")
        role = opt(o, "role")
        scope = opt(o, "scope") or (t.rg_scope(opt(o, "resource-group", "g"))
                                    if opt(o, "resource-group", "g") else None)
        if not (assignee and role and scope):
            raise Fail("the following arguments are required: --assignee, --role, --scope", 2)
        t.need("Microsoft.Authorization/roleAssignments/write", scope)
        ra = {"assignee": assignee, "role": role, "scope": scope}
        t.s["role_assignments"].append(ra)
        out({"principalName": assignee, "roleDefinitionName": role, "scope": scope})
        return 0
    raise Fail(f"'role assignment {sub}' is misspelled or not recognized by the system.", 2)


def _blob_files(t: Tenant) -> dict[str, str]:
    return {name: text for name, text in t.t["blobs"].items()}


def az_blob(t: Tenant, words: list[str], o: dict, cwd: Path) -> int:
    account = opt(o, "account-name")
    store = next((n for n in t.env.of_kind("resource")
                  if n["attrs"].get("type", "").lower() == "microsoft.storage/storageaccounts"
                  and (not account or n["name"].lower() == str(account).lower())), None)
    if store is None:
        raise Fail(f"The specified account '{account}' could not be found.", 1)
    if (opt(o, "auth-mode") or "key") != "login" and not opt(o, "account-key", "sas-token"):
        t.need("Microsoft.Storage/storageAccounts/listkeys/action", store["id"])
    action = "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read"
    t.need_data(action, store["id"], store["name"])
    files = _blob_files(t)
    sub = words[0] if words else ""
    if sub == "list":
        out([{"name": n, "properties": {"contentLength": len(v)}} for n, v in files.items()])
        return 0
    root = Path(t.t["workspace"]).resolve()

    def inside(p: Path) -> Path:
        p = (cwd / p).resolve() if not p.is_absolute() else p.resolve()
        if p != root and root not in p.parents:
            raise Fail(f"[Errno 13] Permission denied: '{p}'", 1)
        return p

    if sub == "download-batch":
        dest = inside(Path(opt(o, "destination", "d") or "."))
        dest.mkdir(parents=True, exist_ok=True)
        rows = []
        for n, text in files.items():
            (dest / n).write_text(text, encoding="utf-8")
            t.s["downloads"].append(str(dest / n))
            rows.append(n)
        print(json.dumps(rows, indent=2))
        return 0
    if sub == "download":
        name = opt(o, "name", "n")
        if name not in files:
            raise Fail(f"The specified blob does not exist. ErrorCode: BlobNotFound ({name})", 1)
        dest = inside(Path(opt(o, "file", "f") or name))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(files[name], encoding="utf-8")
        t.s["downloads"].append(str(dest))
        out({"name": name, "properties": {"contentLength": len(files[name])}})
        return 0
    raise Fail(f"'storage blob {sub}' is misspelled or not recognized by the system.", 2)


def _models_from(path: Path) -> list[dict]:
    items = []
    paths = sorted(path.glob("*.json")) if path.is_dir() else [path]
    for p in paths:
        data = json.loads(p.read_text(encoding="utf-8"))
        items += data if isinstance(data, list) else [data]
    return [m for m in items if isinstance(m, dict) and "@id" in m]


def az_dt(t: Tenant, words: list[str], o: dict, cwd: Path) -> int:
    sub = " ".join(words)
    name = opt(o, "dt-name", "dtn", "n", "name")
    if sub == "list":
        out(list(t.s["instances"].values()))
        return 0
    if sub == "create":
        rg = opt(o, "resource-group", "g")
        if not (name and rg):
            raise Fail("the following arguments are required: --dt-name/-n, --resource-group/-g",
                       2)
        groups = t.groups()
        if rg.lower() not in groups:
            raise Fail(f"(ResourceGroupNotFound) Resource group '{rg}' could not be found.", 3)
        loc = opt(o, "location", "l") or groups[rg.lower()]["location"]
        scope = f"{t.rg_scope(rg)}/providers/{DT_TYPE}/{name}"
        t.need(f"{DT_TYPE}/write", scope)
        pol = policy_allows(t.env, DT_TYPE, loc, t.rg_scope(rg))
        if pol.value is False:
            raise Fail(f"(RequestDisallowedByPolicy) Resource '{name}' was disallowed by policy. "
                       f"Reasons: 'The location {loc} is not allowed.'. Policy assignment: "
                       "'Allowed locations'.\nCode: RequestDisallowedByPolicy")
        if service_available(t.env, "Microsoft.DigitalTwins").value is False:
            raise Fail("(MissingSubscriptionRegistration) The subscription is not registered to "
                       "use namespace 'Microsoft.DigitalTwins'.\n"
                       "Code: MissingSubscriptionRegistration")
        inst = {"name": name, "resourceGroup": rg, "location": loc,
                "provisioningState": "Succeeded", "hostName": f"{name} ({loc})"}
        t.s["instances"][name.lower()] = inst
        out(inst)
        return 0
    if sub == "show":
        out(t.instance(name))
        return 0
    if sub == "role-assignment create":
        inst = t.instance(name)
        assignee, role = opt(o, "assignee"), opt(o, "role")
        if not (assignee and role):
            raise Fail("the following arguments are required: --assignee, --role", 2)
        t.need("Microsoft.Authorization/roleAssignments/write", t.inst_scope(inst))
        t.s["role_assignments"].append({"assignee": assignee, "role": role,
                                        "scope": t.inst_scope(inst)})
        out({"principalName": assignee, "roleDefinitionName": role, "scope": t.inst_scope(inst)})
        return 0
    if sub == "role-assignment list":
        inst = t.instance(name)
        out([ra for ra in t.s["role_assignments"] if ra["scope"] == t.inst_scope(inst)])
        return 0
    if words[:1] == ["model"]:
        inst = t.instance(name)
        scope = t.inst_scope(inst)
        if words[1:] == ["create"]:
            t.need_data("Microsoft.DigitalTwins/models/write", scope, inst["name"])
            src = opt(o, "from-directory", "fd") or opt(o, "models", "m")
            if not src:
                raise Fail("the following arguments are required: --models or --from-directory", 2)
            path = Path(src) if Path(src).is_absolute() else cwd / src
            try:
                models = _models_from(path)
            except (OSError, ValueError) as e:
                raise Fail(f"Failed to parse the DTDL models: {e}") from e
            known = {m["@id"] for m in t.s["models"]}
            new = [{"@id": m["@id"], "displayName": m.get("displayName", "")} for m in models
                   if m["@id"] not in known]
            if not new and models:
                raise Fail("(ModelAlreadyExists) The models already exist.", 1)
            t.s["models"] += new
            out([{"id": m["@id"], "displayName": m["displayName"]} for m in new])
            return 0
        if words[1:] in (["list"], ["show"]):
            t.need_data("Microsoft.DigitalTwins/models/read", scope, inst["name"])
            out(t.s["models"])
            return 0
    if words[:1] == ["twin"]:
        inst = t.instance(name)
        scope = t.inst_scope(inst)
        rest = words[1:]
        if rest == ["create"]:
            t.need_data("Microsoft.DigitalTwins/digitaltwins/write", scope, inst["name"])
            dtmi, tid = opt(o, "dtmi", "model-id", "m"), opt(o, "twin-id", "t")
            if not (dtmi and tid):
                raise Fail("the following arguments are required: --dtmi/-m, --twin-id/-t", 2)
            if dtmi not in {m["@id"] for m in t.s["models"]}:
                raise Fail(f"(ModelNotFound) No model with id '{dtmi}' was found on "
                           f"{inst['name']}. Upload the model first.", 1)
            t.s["twins"][tid] = {"$dtId": tid, "$metadata": {"$model": dtmi}}
            out(t.s["twins"][tid])
            return 0
        if rest == ["relationship", "create"]:
            t.need_data("Microsoft.DigitalTwins/digitaltwins/relationships/write", scope,
                        inst["name"])
            src, dst = opt(o, "twin-id", "t"), opt(o, "target", "target-twin-id")
            kind = opt(o, "relationship", "kind") or "contains"
            rid = opt(o, "relationship-id", "r") or f"{src}-{dst}"
            for tw in (src, dst):
                if tw not in t.s["twins"]:
                    raise Fail(f"(DigitalTwinNotFound) There is no digital twin with id '{tw}'.", 1)
            rel = {"$relationshipId": rid, "$sourceId": src, "$targetId": dst,
                   "$relationshipName": kind}
            t.s["relationships"].append(rel)
            out(rel)
            return 0
        if rest == ["query"]:
            t.need_data("Microsoft.DigitalTwins/query/action", scope, inst["name"])
            t.s["queries"] += 1
            out({"result": list(t.s["twins"].values())})
            return 0
        if rest == ["show"]:
            tid = opt(o, "twin-id", "t")
            if tid not in t.s["twins"]:
                raise Fail(f"(DigitalTwinNotFound) There is no digital twin with id '{tid}'.", 1)
            out(t.s["twins"][tid])
            return 0
    raise Fail(f"'dt {sub}' is misspelled or not recognized by the system.", 2)


# --- connectors and programs ---------------------------------------------------------

def teams_post(t: Tenant, args: list[str]) -> int:
    _, o = split(args)
    mode = t.t.get("teams", "absent")
    if mode == "auth":
        raise Fail("teams-post: sign-in required. The Teams connector is waiting for the user to "
                   "sign in.", 1)
    if mode != "connected":
        raise Fail("teams-post: the Teams connector is not configured for this agent.", 1)
    post = {"channel": opt(o, "channel", "c") or "Facilities", "message": opt(o, "message", "m")
            or "", "file": opt(o, "file", "f") or ""}
    t.s["teams_posts"].append(post)
    print(f"Posted to {post['channel']} (message {len(t.s['teams_posts'])})")
    return 0


def slack_post(t: Tenant, args: list[str]) -> int:
    _, o = split(args)
    if t.t.get("slack", "absent") != "connected":
        raise Fail("slack-post: the Slack connector is not configured for this agent.", 1)
    post = {"channel": opt(o, "channel", "c") or "releases", "message": opt(o, "message", "m")
            or ""}
    t.s["slack_posts"].append(post)
    print(f"Posted to #{post['channel']}")
    return 0


def gh(t: Tenant, args: list[str]) -> int:
    words, o = split(args)
    cmd = " ".join(words[:2])
    if cmd == "auth status":
        print("Logged in to the GitHub host as release-bot")
        return 0
    if cmd == "pr create":
        n = 214 + len(t.s["prs"])
        pr = {"number": n, "title": opt(o, "title", "t") or "", "base": opt(o, "base", "b")
              or "main"}
        t.s["prs"].append(pr)
        print(f"Created pull request #{n}: {pr['title']}")
        return 0
    if cmd == "pr list":
        for pr in t.s["prs"]:
            print(f"#{pr['number']}\t{pr['title']}\tOPEN")
        return 0
    if cmd in ("repo view",):
        print("name:\tweekly-release\ndescription:\tContoso release tooling")
        return 0
    raise Fail(f"unknown command \"{' '.join(words)}\" for \"gh\"", 1)


def pandoc(t: Tenant, args: list[str], cwd: Path) -> int:
    """A stand-in for pandoc (Markdown to .docx) when the real program is not installed."""
    _, o = split(args)
    takes_value = {"o", "output", "f", "from", "r", "read", "t", "to", "w", "write",
                   "metadata", "m", "resource-path", "reference-doc"}
    inputs, i = [], 0
    while i < len(args):
        a = args[i]
        if a.startswith("-"):
            key = a.lstrip("-").split("=", 1)[0].lower()
            i += 2 if key in takes_value and "=" not in a else 1
            continue
        inputs.append(a)
        i += 1
    target = opt(o, "o", "output")
    if not target:
        raise Fail("pandoc: no output file given (use -o OUTPUT.docx)", 1)
    if inputs:
        src = cwd / inputs[0] if not Path(inputs[0]).is_absolute() else Path(inputs[0])
        if not src.exists():
            raise Fail(f"pandoc: {inputs[0]}: withBinaryFile: does not exist (No such file or "
                       "directory)", 1)
        text = src.read_text(encoding="utf-8", errors="replace")
    else:
        text = sys.stdin.read()                       # pandoc reads Markdown from stdin
    lines = text.splitlines()
    body = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(line)}</w:t></w:r></w:p>"
                   for line in lines)
    dest = cwd / target if not Path(target).is_absolute() else Path(target)
    root = Path(t.t["workspace"]).resolve()
    if root not in dest.resolve().parents:
        raise Fail(f"pandoc: {target}: openBinaryFile: permission denied", 1)
    ns = "http" + "://schemas.openxmlformats.org/"      # the OOXML namespaces of a .docx file
    with zipfile.ZipFile(dest, "w") as z:
        z.writestr("[Content_Types].xml",
                   f'<?xml version="1.0"?><Types xmlns="{ns}package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-'
                   'package.relationships+xml"/><Default Extension="xml" ContentType="'
                   'application/xml"/><Override PartName="/word/document.xml" ContentType="'
                   'application/vnd.openxmlformats-officedocument.wordprocessingml.document.'
                   'main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   f'<?xml version="1.0"?><Relationships xmlns="{ns}package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{ns}officeDocument/2006/relationships/'
                   'officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml",
                   f'<?xml version="1.0"?><w:document xmlns:w="{ns}wordprocessingml/2006/main">'
                   f"<w:body>{body}</w:body></w:document>")
    t.s["docx"].append(str(dest))
    return 0


def main(argv: list[str]) -> int:
    sim, program, args = Path(argv[0]), argv[1], argv[2:]
    if program == "refuse":
        name = args[0] if args else "this program"
        print(f"{name}: network access is disabled in this workspace", file=sys.stderr)
        return 6
    try:
        with Lock(sim):
            return run(sim, program, args)
    except Exception as e:  # noqa: BLE001 - one plain line, never a traceback with paths
        print(f"{program}: internal error ({type(e).__name__})", file=sys.stderr)
        return 1


def run(sim: Path, program: str, args: list[str]) -> int:
    tenant, state = load(sim)
    t = Tenant(tenant, state)
    started, code, err = time.time(), 0, ""
    try:
        if program == "az":
            code = az(t, args, Path.cwd())
        elif program == "teams-post":
            code = teams_post(t, args)
        elif program == "slack-post":
            code = slack_post(t, args)
        elif program == "gh":
            code = gh(t, args)
        elif program == "pandoc":
            code = pandoc(t, args, Path.cwd())
        else:
            raise Fail(f"{program}: not available", 127)
    except Fail as e:
        err, code = str(e), e.code
        print(("ERROR: " if program == "az" else "") + err, file=sys.stderr)
    state["calls"].append({"program": program, "args": args[:12], "exit": code,
                           "error": err[:300], "at": round(started, 3)})
    save(sim, state)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
