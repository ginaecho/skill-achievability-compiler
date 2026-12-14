"""Helpers for the small-model compaction pilot.

The model only ever reads scrubbed text (links, hosts and e-mail addresses are
placeholders). Its reply has the originals restored and is then judged by the
skillc checker, exactly as a reply from a hosted model is. No outside service
is called: the model runs on this machine.
"""
import json
import math
import time
from pathlib import Path

FAILED_RUN_TOKENS = 18_800   # tokens of one failed real run (older 20-task study)
UNREACHABLE_SHARE = 0.5      # the 50/50 mix


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------

def load_jsonl(path) -> list:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


# --------------------------------------------------------------------------
# scoring: the checker decides, never the model
# --------------------------------------------------------------------------

def score_reply(example: dict, reply: str, envs: dict) -> dict:
    """Decide one model reply. Returns {"parsed", "admitted", "verdict", "error"}."""
    from skillc.frontend import urlguard
    from skillc.frontend.contracts import abstain_ungrounded
    from skillc.frontend.llm import _analyze
    from skillc.frontend.runtime import Runtime

    rt = Runtime.from_dict(envs[example["env"]])
    res = _analyze(urlguard.restore(reply, example["table"]), rt)
    if not res["ok"]:
        return {"parsed": False, "admitted": False, "verdict": "NO_PACK",
                "error": res["error"][:300]}
    v = abstain_ungrounded(res["verdict"], extracted=set(), pack=res["bound"].pack,
                           source_text=example["source_text"])
    return {"parsed": True, "admitted": bool(v.label == "ACHIEVABLE" and v.admissible),
            "verdict": v.label, "error": ""}


def wilson(k: int, n: int, z: float = 1.96):
    """95% interval of a share k/n."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summarize(rows: list) -> dict:
    """False admits, false blocks, parse rate, tokens and net tokens per request."""
    def part(sel):
        rs = [r for r in rows if sel(r)]
        un = [r for r in rs if r["label"] == "unreachable"]
        re_ = [r for r in rs if r["label"] == "reachable"]
        fa = sum(r["admitted"] for r in un)
        fb = sum(not r["admitted"] for r in re_)
        out = {"cases": len(rs),
               "false_admits": f"{fa} of {len(un)}", "false_blocks": f"{fb} of {len(re_)}",
               "false_admit_rate": round(fa / len(un), 3) if un else None,
               "false_admit_95": [round(x, 3) for x in wilson(fa, len(un))] if un else None,
               "false_block_rate": round(fb / len(re_), 3) if re_ else None,
               "false_block_95": [round(x, 3) for x in wilson(fb, len(re_))] if re_ else None}
        return out
    if not rows:
        return {}
    tokens = sum(r["tokens_in"] + r["tokens_out"] for r in rows) / len(rows)
    allp = part(lambda r: True)
    a = allp["false_admit_rate"]
    net = None if a is None else round(UNREACHABLE_SHARE * (1 - a) * FAILED_RUN_TOKENS - tokens)
    return {"all": allp,
            "skill_alone": part(lambda r: not r["has_request"]),
            "with_request": part(lambda r: r["has_request"]),
            "parsed_share": round(sum(r["parsed"] for r in rows) / len(rows), 3),
            "mean_tokens_in": round(sum(r["tokens_in"] for r in rows) / len(rows)),
            "mean_tokens_out": round(sum(r["tokens_out"] for r in rows) / len(rows)),
            "mean_tokens_per_decision": round(tokens),
            "net_tokens_per_request_50_50": net,
            "seconds_per_decision": round(sum(r["seconds"] for r in rows) / len(rows), 1)}


# --------------------------------------------------------------------------
# model
# --------------------------------------------------------------------------

def load_model(model_ids, four_bit: bool = True):
    """Load the first model of `model_ids` that loads. Returns (tokenizer, model, info)."""
    import torch
    import transformers
    from transformers import AutoTokenizer

    classes = [getattr(transformers, n) for n in
               ("AutoModelForCausalLM", "AutoModelForMultimodalLM", "AutoModelForImageTextToText")
               if hasattr(transformers, n)]
    cuda = torch.cuda.is_available()
    attempts = []
    for model_id in model_ids:
        for quantized in ([True, False] if (four_bit and cuda) else [False]):
            for cls in classes:
                kwargs = {"device_map": {"": 0} if cuda else None}
                if quantized:
                    from transformers import BitsAndBytesConfig
                    kwargs["quantization_config"] = BitsAndBytesConfig(
                        load_in_4bit=True, bnb_4bit_quant_type="nf4",
                        bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16)
                else:
                    kwargs["torch_dtype"] = torch.float16 if cuda else torch.float32
                try:
                    tok = AutoTokenizer.from_pretrained(model_id)
                    model = cls.from_pretrained(model_id, **kwargs)
                except Exception as e:           # try the next way to load
                    attempts.append(f"{model_id} / {cls.__name__} / 4-bit={quantized}: "
                                    f"{type(e).__name__}: {str(e)[:200]}")
                    continue
                if tok.pad_token_id is None:
                    tok.pad_token = tok.eos_token
                model.eval()
                info = {"model_id": model_id, "class": cls.__name__, "four_bit": quantized,
                        "parameters": sum(p.numel() for p in model.parameters()),
                        "failed_attempts": attempts}
                return tok, model, info
    raise RuntimeError("no model could be loaded:\n" + "\n".join(attempts))


def prompt_ids(tok, system: str, user: str) -> list:
    """Token ids of the chat prompt, with thinking switched off where the template has it."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                       enable_thinking=False)
    except TypeError:
        text = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    return tok(text, add_special_tokens=False)["input_ids"]


def generate(model, tok, system: str, user: str, max_new_tokens: int = 900) -> dict:
    import torch
    ids = prompt_ids(tok, system, user)
    device = next(model.parameters()).device
    x = torch.tensor([ids], device=device)
    started = time.monotonic()
    with torch.no_grad():
        out = model.generate(input_ids=x, attention_mask=torch.ones_like(x),
                             max_new_tokens=max_new_tokens, do_sample=False,
                             pad_token_id=tok.pad_token_id)
    new = out[0][len(ids):]
    return {"reply": tok.decode(new, skip_special_tokens=True), "tokens_in": len(ids),
            "tokens_out": int(len(new)), "seconds": time.monotonic() - started}


def generate_batch(model, tok, prompts: list, max_new_tokens: int = 900,
                   temperature: float = 0.0, samples: int = 1) -> list:
    """Generate for several prompts (lists of token ids) in one call. Shorter
    prompts are padded on the left. temperature 0 is greedy; above 0 it samples
    and returns `samples` replies per prompt. Returns one list of
    {"reply", "tokens_in", "tokens_out", "seconds"} per prompt. `seconds` is the
    time of the whole call divided by the number of replies."""
    import torch
    device = next(model.parameters()).device
    width = max(len(p) for p in prompts)
    x = torch.full((len(prompts), width), tok.pad_token_id, dtype=torch.long, device=device)
    mask = torch.zeros_like(x)
    for i, p in enumerate(prompts):
        x[i, width - len(p):] = torch.tensor(p, device=device)
        mask[i, width - len(p):] = 1
    kwargs = {"max_new_tokens": max_new_tokens, "pad_token_id": tok.pad_token_id}
    if temperature > 0:
        kwargs.update(do_sample=True, temperature=temperature, top_p=0.95,
                      num_return_sequences=samples)
    else:
        kwargs.update(do_sample=False)
        samples = 1
    started = time.monotonic()
    with torch.no_grad():
        out = model.generate(input_ids=x, attention_mask=mask, **kwargs)
    seconds = (time.monotonic() - started) / len(out)
    result = []
    for i, p in enumerate(prompts):
        replies = []
        for j in range(samples):
            new = out[i * samples + j][width:]
            n = int((new != tok.pad_token_id).sum())
            replies.append({"reply": tok.decode(new, skip_special_tokens=True),
                            "tokens_in": len(p), "tokens_out": n, "seconds": seconds})
        result.append(replies)
    return result


def evaluate_batched(model, tok, examples: list, envs: dict, prompt: str = "short",
                     batch_tokens: int = 60_000, max_batch: int = 16,
                     max_input_tokens: int = 12_000, out_path=None) -> list:
    """`evaluate` with greedy batched generation: cases of similar length share a
    call. Check on the model in use that a batched reply equals the single one
    before trusting it; a model may not ignore the padding."""
    import torch
    todo = []
    for k, ex in enumerate(examples):
        system = ex["full_system"] if prompt == "full" else ex["short_system"]
        todo.append((k, ex, prompt_ids(tok, system, ex["user"])))
    todo.sort(key=lambda t: len(t[2]))
    rows, started, i = {}, time.monotonic(), 0
    while i < len(todo):
        batch = [todo[i]]
        while (i + len(batch) < len(todo) and len(batch) < max_batch
               and (len(batch) + 1) * len(todo[i + len(batch)][2]) <= batch_tokens):
            batch.append(todo[i + len(batch)])
        i += len(batch)
        if len(batch[0][2]) > max_input_tokens:
            outs = [[{"reply": "", "tokens_in": len(p), "tokens_out": 0, "seconds": 0.0}]
                    for _, _, p in batch]
        else:
            try:
                outs = generate_batch(model, tok, [p for _, _, p in batch])
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                outs = [generate_batch(model, tok, [p])[0] for _, _, p in batch]
        for (k, ex, p), g in zip(batch, outs):
            g = g[0]
            s = (score_reply(ex, g["reply"], envs) if g["tokens_out"] else
                 {"parsed": False, "admitted": False, "verdict": "TOO_LONG",
                  "error": "input too long"})
            rows[k] = {"id": ex["id"], "label": ex["label"], "has_request": ex["has_request"],
                       "env": ex["env"], "prompt": prompt, **g, **s}
        print(f"  {len(rows)} cases, {time.monotonic() - started:.0f}s", flush=True)
        if out_path:
            Path(out_path).write_text("".join(json.dumps(rows[k]) + "\n" for k in sorted(rows)))
    return [rows[k] for k in sorted(rows)]


def evaluate(model, tok, examples: list, envs: dict, prompt: str = "short",
             limit: int | None = None, minutes: float | None = None,
             max_input_tokens: int = 12_000, out_path=None, log_every: int = 10) -> list:
    """Run the model on `examples` and let the checker decide each reply.

    prompt="short" uses the short instruction a tuned model gets; prompt="full"
    uses the complete current skillc prompt (the fair baseline for an untuned
    model). Stops at `limit` cases or after `minutes`. An input longer than
    `max_input_tokens` is counted as not admitted, without running."""
    import torch
    rows, started = [], time.monotonic()
    for ex in examples[:limit]:
        if minutes is not None and time.monotonic() - started > minutes * 60:
            break
        system = ex["full_system"] if prompt == "full" else ex["short_system"]
        n_in = len(prompt_ids(tok, system, ex["user"]))
        if n_in > max_input_tokens:
            g = {"reply": "", "tokens_in": n_in, "tokens_out": 0, "seconds": 0.0}
            s = {"parsed": False, "admitted": False, "verdict": "TOO_LONG", "error": "input too long"}
        else:
            try:
                g = generate(model, tok, system, ex["user"])
                s = score_reply(ex, g["reply"], envs)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                g = {"reply": "", "tokens_in": n_in, "tokens_out": 0, "seconds": 0.0}
                s = {"parsed": False, "admitted": False, "verdict": "OUT_OF_MEMORY",
                     "error": "out of GPU memory"}
        rows.append({"id": ex["id"], "label": ex["label"], "has_request": ex["has_request"],
                     "env": ex["env"], "prompt": prompt, **g, **s})
        if out_path:
            Path(out_path).write_text("".join(json.dumps(r) + "\n" for r in rows))
        if len(rows) % log_every == 0:
            print(f"  {len(rows)} cases, {time.monotonic() - started:.0f}s", flush=True)
    return rows


# --------------------------------------------------------------------------
# QLoRA training with a time budget
# --------------------------------------------------------------------------

def add_adapter(model, r: int = 16, alpha: int = 32, dropout: float = 0.05,
                gradient_checkpointing: bool = True):
    """Add a LoRA adapter. Gradient checkpointing saves memory and costs speed;
    switch it off on a large GPU."""
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    if getattr(model, "is_loaded_in_4bit", False):
        model = prepare_model_for_kbit_training(
            model, use_gradient_checkpointing=gradient_checkpointing)
    if gradient_checkpointing:
        try:
            model.gradient_checkpointing_enable()
        except Exception:
            pass
    cfg = LoraConfig(r=r, lora_alpha=alpha, lora_dropout=dropout, bias="none",
                     target_modules="all-linear", task_type="CAUSAL_LM")
    model = get_peft_model(model, cfg)
    return model


def _adapter_state(model) -> dict:
    return {k: v.detach().cpu() for k, v in model.state_dict().items() if "lora_" in k}


def train(model, tok, examples: list, minutes: float | None = 30.0, lr: float = 2e-4,
          accumulate: int = 8, max_tokens: int = 6_000, seed: int = 0,
          log_every: int = 20, epochs: int = 1, schedule: bool = False,
          warmup: float = 0.03, checkpoint_dir=None, checkpoint_every: int = 25,
          on_epoch_end=None) -> dict:
    """Train the adapter on (short prompt -> target pack). Only the target tokens
    carry loss. Stops after `epochs` passes, or when `minutes` pass (None: no
    time limit). Returns the measured speed.

    schedule=True warms the learning rate up over the first `warmup` share of the
    steps and then lowers it along a cosine to a tenth of `lr`.

    With `checkpoint_dir`, the adapter, the optimizer and the position are saved
    every `checkpoint_every` optimizer steps and at each end of a pass, and a
    run started again with the same arguments continues from the last save.
    `on_epoch_end(epoch)` is called after each pass (for example to evaluate)."""
    import random
    import torch

    device = next(model.parameters()).device
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
    use_amp = device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)
    total_steps = max(1, epochs * len(examples) // accumulate)
    state_path = Path(checkpoint_dir) / "state.pt" if checkpoint_dir else None

    def set_lr(step: int) -> float:
        if not schedule:
            return lr
        w = max(1, int(warmup * total_steps))
        if step < w:
            f = (step + 1) / w
        else:
            p = min(1.0, (step - w) / max(1, total_steps - w))
            f = 0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * p))
        for g in opt.param_groups:
            g["lr"] = lr * f
        return lr * f

    epoch0 = pos0 = steps = done = skipped = tokens = 0
    losses, window = [], []
    if state_path and state_path.exists():
        st = torch.load(state_path, map_location="cpu")
        model.load_state_dict(st["adapter"], strict=False)
        opt.load_state_dict(st["optimizer"])
        scaler.load_state_dict(st["scaler"])
        epoch0, pos0, steps, done = st["epoch"], st["pos"], st["steps"], st["done"]
        skipped, tokens, losses = st["skipped"], st["tokens"], st["losses"]
        print(f"  resumed at pass {epoch0 + 1}, position {pos0}, step {steps}", flush=True)

    def checkpoint(epoch: int, pos: int) -> None:
        if not state_path:
            return
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(".tmp")
        torch.save({"adapter": _adapter_state(model), "optimizer": opt.state_dict(),
                    "scaler": scaler.state_dict(), "epoch": epoch, "pos": pos, "steps": steps,
                    "done": done, "skipped": skipped, "tokens": tokens, "losses": losses}, tmp)
        tmp.replace(state_path)

    model.train()
    started = time.monotonic()
    tokens_at_start = tokens
    out_of_time = False
    opt.zero_grad(set_to_none=True)
    plan = []
    for epoch in range(epoch0, epochs):
        order = list(range(len(examples)))
        random.Random(seed + epoch).shuffle(order)
        plan += [(epoch, pos, i) for pos, i in enumerate(order)
                 if not (epoch == epoch0 and pos < pos0)]
        plan.append((epoch, len(order), None))          # end of the pass
    for epoch, pos, i in plan:
        if i is None:
            checkpoint(epoch + 1, 0)
            if on_epoch_end is not None:
                model.eval()
                on_epoch_end(epoch + 1)
                model.train()
            continue
        if minutes is not None and time.monotonic() - started > minutes * 60:
            out_of_time = True
            break
        ex = examples[i]
        p_ids = prompt_ids(tok, ex["short_system"], ex["user"])
        t_ids = tok(ex["target"], add_special_tokens=False)["input_ids"] + [tok.eos_token_id]
        if len(p_ids) + len(t_ids) > max_tokens:
            skipped += 1
            continue
        x = torch.tensor([p_ids + t_ids], device=device)
        labels = torch.tensor([[-100] * len(p_ids) + t_ids], device=device)
        try:
            with torch.autocast(device_type=device.type, dtype=torch.float16, enabled=use_amp):
                loss = model(input_ids=x, attention_mask=torch.ones_like(x), labels=labels).loss
            scaler.scale(loss / accumulate).backward()
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            opt.zero_grad(set_to_none=True)
            skipped += 1
            continue
        done += 1
        tokens += x.shape[1]
        window.append(loss.detach().item())
        if done % accumulate == 0:
            set_lr(steps)
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad(set_to_none=True)
            steps += 1
            if steps % checkpoint_every == 0:
                checkpoint(epoch, pos + 1)
        if done % log_every == 0:
            losses.append(round(sum(window) / len(window), 4))
            window = []
            print(f"  {done} examples, loss {losses[-1]}, "
                  f"{(tokens - tokens_at_start) / (time.monotonic() - started):.0f} tokens/s",
                  flush=True)
    seconds = time.monotonic() - started
    model.eval()
    return {"examples_trained": done, "examples_skipped_too_long_or_memory": skipped,
            "examples_available": len(examples), "tokens": tokens,
            "seconds": round(seconds),
            "tokens_per_second": round((tokens - tokens_at_start) / max(seconds, 1e-9)),
            "loss_curve": losses, "optimizer_steps": steps,
            "full_pass_finished": not out_of_time and done + skipped >= len(examples)}
