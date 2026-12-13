"""CPU smoke test of pilot_lib with a tiny random model. No download, no GPU.

It checks the plumbing only: prompt building, loss masking, the training loop,
generation and checker scoring. A random model writes no valid pack, so every
reply must score as not parsed; a teacher pack fed through the same scorer must
score as right.
"""
import json
import sys

sys.path.insert(0, sys.argv[1])
import pilot_lib as L
import torch
from tokenizers import Tokenizer, models, pre_tokenizers, trainers, decoders
from transformers import LlamaConfig, LlamaForCausalLM, PreTrainedTokenizerFast

D = sys.argv[1].rstrip("/") + "/"
envs = json.load(open(D + "envs.json"))
train = L.load_jsonl(D + "train.jsonl")[:40]
dev = L.load_jsonl(D + "dev.jsonl")[:4]

t = Tokenizer(models.BPE(unk_token="<unk>"))
t.pre_tokenizer = pre_tokenizers.ByteLevel()
t.decoder = decoders.ByteLevel()
t.train_from_iterator((e["user"] + e["target"] for e in train),
                      trainers.BpeTrainer(vocab_size=800, special_tokens=["<unk>", "<eos>", "<pad>"]))
tok = PreTrainedTokenizerFast(tokenizer_object=t, unk_token="<unk>", eos_token="<eos>", pad_token="<pad>")
tok.chat_template = ("{% for m in messages %}<|{{ m['role'] }}|>\n{{ m['content'] }}\n{% endfor %}"
                     "{% if add_generation_prompt %}<|assistant|>\n{% endif %}")
torch.manual_seed(0)
model = LlamaForCausalLM(LlamaConfig(vocab_size=len(tok), hidden_size=64, intermediate_size=128,
                                     num_hidden_layers=2, num_attention_heads=4,
                                     max_position_embeddings=16384, pad_token_id=tok.pad_token_id,
                                     eos_token_id=tok.eos_token_id, bos_token_id=tok.eos_token_id))
model = L.add_adapter(model)
trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
stats = L.train(model, tok, train, minutes=1.0, accumulate=4, max_tokens=12000, log_every=10)
print("train:", json.dumps(stats))
assert trainable > 0 and stats["examples_trained"] > 0
assert stats["loss_curve"][-1] < stats["loss_curve"][0], "loss did not fall"
rows = L.evaluate(model, tok, dev, envs, prompt="short", log_every=2)
rows += L.evaluate(model, tok, dev[:1], envs, prompt="full")
assert all(not r["parsed"] and not r["admitted"] for r in rows)
print("eval:", json.dumps(L.summarize(rows)))
ex = train[0]
good = L.score_reply(ex, ex["target"], envs)
assert good["parsed"] and good["admitted"] == (ex["label"] == "reachable")
print("teacher pack through the scorer:", good)
print("SMOKE TEST PASSED")
