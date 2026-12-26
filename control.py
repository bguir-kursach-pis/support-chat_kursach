"""Контрольный прогон. Запуск из корня проекта при работающей Ollama."""
import json
import hashlib
import time
from pathlib import Path
from summarizer import summarize_thread, MODEL, ROOT, build_messages, post_json
from evaluate import scores


def main():
    paths = ['data/control20.json', 'data/demo_examples.json', 'summarizer.py', 'evaluate.py', 'control.py']
    hashes = {f: hashlib.sha256((ROOT/f).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for f in paths}
    data = json.loads((ROOT/paths[0]).read_bytes())
    assert len(data) == 20
    out = ROOT/'results'/'v5'
    out.mkdir(exist_ok=True, parents=True)
    info = post_json('/api/show', {'model': MODEL})
    meta = dict(files=hashes, model=MODEL, details=info.get('details'), primary=5, threshold=0.30)
    rows = []
    for i, case in enumerate(data, 1):
        for n in (0, 2, 5):
            assert case['reference'] not in str(build_messages(case['text'], n))
            start = time.monotonic()
            answer = summarize_thread(case['text'], n)
            summary = answer['summary']
            rows.append(dict(case=i, shots=n, summary=summary,
                             retried=answer['retried'], restored=answer.get('restored', []),
                             warnings=answer['warnings'], seconds=round(time.monotonic()-start,3),
                             **scores(case, summary)))
            meta['options'] = answer['options']
            (out/'control20.json').write_text(json.dumps(dict(meta=meta, rows=rows), ensure_ascii=False, indent=2), encoding='utf8')
        print(i, '/ 20', flush=True)


if __name__ == '__main__':
    main()
