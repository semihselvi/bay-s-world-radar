import argparse, csv, json, re, time
from pathlib import Path
ROOT = Path(__file__).parent
MODEL = 'facebook/m2m100_1.2B'

def cases():
    data = json.loads((ROOT/'cases.json').read_text(encoding='utf-8'))
    assert len({x['id'] for x in data}) == 15
    for item in data:
        assert set(item['refs']) == {'tr','en','ru'} - {item['source']}
    return [(x,lang,ref) for x in data for lang,ref in x['refs'].items()]

def number_flags(text, expected):
    return [n for n in expected if not re.search(r'(?<!\d)'+re.escape(n)+r'(?!\d)', text)]

def main():
    p=argparse.ArgumentParser(); p.add_argument('--check',action='store_true'); a=p.parse_args()
    pairs=cases(); assert len(pairs)==30
    assert number_flags('45 minutes', ['45']) == []
    assert number_flags('145 minutes', ['45']) == ['45']
    if a.check:
        print('Fixture and numeric diagnostic checks passed; 30 translation cases. No model executed.'); return
    import torch
    from transformers import M2M100Tokenizer, M2M100ForConditionalGeneration
    from sacrebleu.metrics import CHRF
    torch.set_num_threads(4)
    tok=M2M100Tokenizer.from_pretrained(MODEL)
    model=M2M100ForConditionalGeneration.from_pretrained(MODEL, use_safetensors=False, trust_remote_code=False).eval()
    metric=CHRF(word_order=2); rows=[]
    for x,target,ref in pairs:
        tok.src_lang=x['source']; inputs=tok(x['text'],return_tensors='pt'); start=time.monotonic()
        with torch.inference_mode():
            output=model.generate(**inputs, forced_bos_token_id=tok.get_lang_id(target),num_beams=4,max_new_tokens=192)
        translation=tok.batch_decode(output,skip_special_tokens=True)[0].strip()
        if not translation: raise RuntimeError(f"Empty output: {x['id']} {target}")
        rows.append(dict(id=x['id'],direction=x['source']+'-'+target,original=x['text'],translation=translation,reference=ref,chrf=round(metric.sentence_score(translation,[ref]).score,2),numeric_review='; '.join(number_flags(translation,x.get('numbers',[]))),seconds=round(time.monotonic()-start,2),human_accuracy='',human_fluency='',critical_error='',review_notes=''))
        print(x['id'],target,rows[-1]['chrf'],flush=True)
    out=ROOT/'results'; out.mkdir(exist_ok=True)
    (out/'translations.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    with (out/'translations.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    print('30 model outputs generated. Human review pending; chrF is not an accuracy percentage.')
if __name__=='__main__': main()
