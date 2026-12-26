"""Независимый тест v5 и парные проверки устойчивости. Запуск из корня проекта."""
from pathlib import Path
import hashlib,json,time,os
from urllib.request import urlopen
from evaluate import scores
from summarizer import summarize_thread,MODEL
from stress import variants

def read(name):
    return json.loads(Path(name).read_bytes())

def run():
    cases=read('data/final20.json')
    old={' '.join(d.get('text',d.get('transcript','')).lower().split())
         for p in Path('data').glob('*.json') if p.stem!='final20' for d in read(p)}
    assert len(cases)==20 and len(old | {' '.join(c['text'].lower().split()) for c in cases})==len(old)+20
    files=['summarizer.py','evaluate.py','stress.py','data/demo_examples.json','data/final20.json','final_check.py']
    meta={p:hashlib.sha256(Path(p).read_bytes().replace(b'\r\n',b'\n')).hexdigest() for p in files}
    meta['model']=next(m['digest'] for m in json.load(urlopen(os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434')+'/api/tags',timeout=10))['models'] if m['name']==MODEL)
    path=Path('results/final_v5.json')
    path.parent.mkdir(exist_ok=True)
    results=read(path) if path.exists() else dict(meta=meta,rows=[])
    if results['meta'] != meta:
        raise ValueError('Изменились файлы или модель. Сохраните предыдущий кеш отдельно.')
    rows=results['rows']
    for variant,n in [('original',5),('original',0),('original',2),('typos',5),('long',5)]:
        for i,c in enumerate(cases,1):
            if variant!='original' and i%5 not in (1,2): continue
            if any((r['case'],r['variant'],r['shots'])==(i,variant,n) for r in rows): continue
            text=dict(variants(c))[variant]
            start=time.monotonic()
            a=summarize_thread(text,n)
            assert a['prompt_version']=='v5'
            s=a['summary']
            rows.append(dict(case=i,variant=variant,shots=n,summary=s,seconds=round(time.monotonic()-start,3),
                chars=len(text),parts=a.get('parts',1),code=c['facts'][0] in ' '.join(s.values()),**scores(c,s)))
            path.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
            print(len(rows),flush=True)
    from bert_score import score
    _,_,bert=score([' '.join(r['summary'].values()) for r in rows],[cases[r['case']-1]['reference'] for r in rows],
        model_type=str(Path('results/rubert-tiny2').resolve()) if Path('results/rubert-tiny2').exists() else 'cointegrated/rubert-tiny2',num_layers=3,batch_size=8,device='cpu',nthreads=2)
    for r,b in zip(rows,bert.tolist(),strict=True):r['bert']=b
    assert len(rows)==76
    Path('evaluation/final_v5.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')

if __name__=='__main__':
    run()
