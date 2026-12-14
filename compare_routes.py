"""Independent comparison using the existing fictional fixtures; not production code."""
import csv, gc, json, time, argparse
from pathlib import Path
from benchmark import cases, number_flags, MODEL
ROOT=Path(__file__).parent

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    pairs=cases()
    pivots=[(x,t,r) for x,t,r in pairs if {x['source'],t}=={'tr','ru'}]
    turkish=[(x,t,r) for x,t,r in pairs if x['source']=='tr' and t=='en']
    english_russian=[(x,t,r) for x,t,r in pairs if x['source']=='en' and t=='ru']
    assert (len(pivots),len(turkish),len(english_russian))==(12,9,3)
    if a.check:
        print('Fixture validation: 12 M2M pivot and 21 OPUS outputs planned.'); return
    import torch
    from transformers import M2M100Tokenizer,M2M100ForConditionalGeneration,MarianTokenizer,MarianMTModel
    from sacrebleu.metrics import CHRF
    torch.set_num_threads(4)
    metric=CHRF(word_order=2)
    rows=[]
    def record(method,x,t,ref,out,intermediate='',elapsed=0):
        if not out.strip(): raise RuntimeError(f'Empty output {method} {x["id"]} {t}')
        row=dict(method=method,id=x['id'],direction=x['source']+'-'+t,original=x['text'],intermediate=intermediate,translation=out,reference=ref,chrf=round(metric.sentence_score(out,[ref]).score,2),numeric_review='; '.join(number_flags(out,x.get('numbers',[]))),seconds=round(elapsed,2),human_accuracy='',critical_error='',review_notes='')
        rows.append(row)
        print(json.dumps(row,ensure_ascii=False),flush=True)
    tok=M2M100Tokenizer.from_pretrained(MODEL)
    model=M2M100ForConditionalGeneration.from_pretrained(MODEL, use_safetensors=False, trust_remote_code=False).eval()
    def m2m(text,source,target):
        tok.src_lang=source
        with torch.inference_mode():
            output=model.generate(**tok(text,return_tensors='pt'),forced_bos_token_id=tok.get_lang_id(target),num_beams=4,max_new_tokens=192)
        return tok.batch_decode(output,skip_special_tokens=True)[0].strip()
    for x,t,ref in pivots:
        start=time.monotonic()
        intermediate=m2m(x['text'],x['source'],'en')
        out=m2m(intermediate,'en',t)
        record('m2m100-via-en',x,t,ref,out,intermediate,time.monotonic()-start)
    del model,tok
    gc.collect()
    def marian_pair(source,target):
        name=f'Helsinki-NLP/opus-mt-{source}-{target}'
        tokenizer=MarianTokenizer.from_pretrained(name)
        model=MarianMTModel.from_pretrained(name,use_safetensors=False,trust_remote_code=False).eval()
        def translate(text):
            with torch.inference_mode():
                out=model.generate(**tokenizer(text,return_tensors='pt'),num_beams=4,max_new_tokens=192)
            return tokenizer.batch_decode(out,skip_special_tokens=True)[0].strip()
        print('Loaded',name,model.config._commit_hash,flush=True)
        return translate
    tr_en=marian_pair('tr','en')
    intermediates={}
    for x,t,ref in turkish:
        start=time.monotonic()
        out=tr_en(x['text'])
        intermediates[x['id']]=(out,time.monotonic()-start)
        record('opus-direct',x,t,ref,out,elapsed=intermediates[x['id']][1])
    del tr_en
    gc.collect()
    en_ru=marian_pair('en','ru')
    for x,t,ref in english_russian:
        start=time.monotonic()
        out=en_ru(x['text'])
        record('opus-direct',x,t,ref,out,elapsed=time.monotonic()-start)
    for x,t,ref in pivots:
        if x['source']!='tr': continue
        inter,previous=intermediates[x['id']]
        start=time.monotonic()
        out=en_ru(inter)
        record('opus-via-en',x,t,ref,out,inter,previous+time.monotonic()-start)
    assert len(rows)==33
    out=ROOT/'comparison-results'; out.mkdir(exist_ok=True)
    (out/'comparison.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    groups={}
    for row in rows:
        groups.setdefault((row['method'],row['direction']),[]).append(row['chrf'])
    for (method,direction),scores in groups.items():
        print('SUMMARY',method,direction,len(scores),round(sum(scores)/len(scores),2),flush=True)
    print('33 outputs generated. Human review required; no automatic publication approval.')
if __name__=='__main__': main()
