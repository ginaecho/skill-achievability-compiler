"""Re-decide saved records with the current binder (no model call) and tabulate."""
import json,sys,collections
from pathlib import Path
sys.path.insert(0,'scripts'); sys.path.insert(0,'src')
import compare_compaction_modes as C
from skillc.frontend import staged
from skillc.frontend.ce import parse_ce_detailed
from skillc.frontend.runtime import bind_runtime, Runtime
from skillc.frontend.contracts import abstain_ungrounded
from skillc.checker import check
def redecide(rec, case):
    rt=Runtime.from_dict(case['runtime'])
    if rec.get('error'): return 'error', None
    if rec['status'] in ('joint','fallback'):
        p=parse_ce_detailed(rec['joint_pack']); b=bind_runtime(p.pack,p.bindings,rt,prune=False)
    elif rec['status']=='composed':
        p=parse_ce_detailed(rec['skill_pack'])
        replies=[r['reply'] for r in rec.get('rounds',[]) if r['stage']=='request' and r['ok']]
        piece=staged.parse_request(staged.extract_request(replies[-1])) if replies else staged.DEFAULT_PIECE
        b=bind_runtime(staged.compose(p.pack,piece), staged.compose_bindings(p.bindings,piece), rt)
    else: return C.outcome(rec), None
    raw=check(b.pack)
    v=abstain_ungrounded(raw, extracted=set(), pack=b.pack, source_text=staged.join_text(case['skill'],case['request']))
    o='ACHIEVABLE' if (v.label=='ACHIEVABLE' and v.admissible) else ('ACHIEVABLE, protocol rejected' if v.label=='ACHIEVABLE' else v.label)
    return o,b
if __name__=='__main__':
    out=Path(sys.argv[1]); cases={c['key']:c for c in C.load_unified_sample()}
    res={}
    for m in sorted(p.name for p in out.iterdir() if p.is_dir()):
        for mode in ('joint','staged'):
            t=collections.Counter(); diff=0
            for k,c in cases.items():
                p=out/m/k/f'{mode}.json'
                if not p.is_file(): continue
                rec=json.loads(p.read_text())
                try: o,b=redecide(rec,c)
                except Exception as e: o,b='redecide-error:'+type(e).__name__,None
                if o!=C.outcome(rec): diff+=1
                res[(m,mode,k)]=(o, dict(b.blocked) if b else {}, {n:s[0] for n,s in getattr(b,'typed',{}).items()} if b else {})
                kind='alone' if c['request'] is None else 'request'
                t[(kind,c['label'],o=='ACHIEVABLE')]+=1; t[(kind,c['label'],'n')]+=1
                t[('all',c['label'],o=='ACHIEVABLE')]+=1; t[('all',c['label'],'n')]+=1
            print(m,mode,'changed by re-decide:',diff,'|',' | '.join(f"{kd}: reach {t[(kd,'reachable',True)]}/{t[(kd,'reachable','n')]} unreach {t[(kd,'unreachable',True)]}/{t[(kd,'unreachable','n')]}" for kd in ('all','alone','request')))
    json.dump({'|'.join(k):v for k,v in res.items()},open(sys.argv[2],'w'),indent=1)
