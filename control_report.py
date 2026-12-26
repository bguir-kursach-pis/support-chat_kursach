"""После python control.py запустите python control_report.py. Результаты в results/."""
import hashlib
from html import escape
import json
from pathlib import Path
from statistics import mean
from bert_score import score
from evaluate import scores

root = Path(__file__).resolve().parent
dest = root / 'results' / 'v5'
data = json.loads((dest/'control20.json').read_bytes())
cases = json.loads((root/'data/control20.json').read_bytes())
rows = data['rows']
for name, checksum in data['meta']['files'].items():
    if hashlib.sha256((root/name).read_bytes().replace(b'\r\n', b'\n')).hexdigest() != checksum:
        raise ValueError(name)
if len(rows) != 60 or {(r['case'], r['shots']) for r in rows} != {(i,n) for i in range(1,21) for n in (0,2,5)}:
    raise ValueError('Нет полного набора ответов')
texts = [' '.join(r['summary'].values()) for r in rows]
refs = [cases[r['case']-1]['reference'] for r in rows]
folder = root/'results/rubert-tiny2'
name = 'cointegrated/rubert-tiny2'
_, _, bert = score(texts, refs, model_type=str(folder) if (folder/'model.safetensors').exists() else name,
                   num_layers=3, batch_size=8, device='cpu', nthreads=2)
data['meta']['version'] = 'v5'
data['meta']['bert'] = dict(model=name, layer=3)
for r, value, text in zip(rows, bert.tolist(), texts, strict=True):
    c = cases[r['case']-1]
    for k, v in scores(c, r['summary']).items():
        if abs(v-r[k]) > 1e-8:
            raise ValueError(k)
    r['bert'] = value
    r['code'] = c['facts'][0].casefold() in text.casefold()
def fmt(n):
    return f'{n:.4f}'.replace('.', ',')
page = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Контрольная проверка сводок</title><style>
body{max-width:1080px;margin:auto;padding:4%;background:#eff6f2;color:#15372a;font:16px/1.5 system-ui}
h1{line-height:1.2}small{color:#416c5a}details,section{background:white;border-radius:16px;padding:18px;margin:12px 0}
summary{cursor:pointer;font-weight:600}section{overflow:auto}table{width:100%;text-align:right;border-collapse:collapse}
td,th{padding:10px;border-bottom:1px solid #d9e8df}tr:last-child,aside{background:#dff4e8}
aside,article{padding:14px;border-radius:12px}article{background:#f4f8f6}div{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(255px,100%),1fr));gap:10px}
pre{white-space:pre-wrap;font:inherit}b{color:#065b41}p{margin-top:4px}</style>
<small>БГУИР · ПИС · 381573</small><h1>Повторная проверка сводок после исправлений</h1>
<p>Qwen3:4b · 20 синтетических обращений · 60 сводок. Основной режим использует 5 примеров. Проверка повторена на знакомых сценариях из e679bcb. Показаны итоговые сводки после программной сверки кодов и сумм.</p>
<section><table><tr><th>Примеров</th><th>ROUGE-L F1</th><th>BERTScore F1</th><th>F1 слов</th><th>Точные фразы</th><th>Код сохранён</th></tr>"""
data['means'] = {}
for n in [0,2,5]:
    part = [r for r in rows if r['shots']==n]
    metrics = {k:mean(r[k] for r in part) for k in ['rouge_l','bert','token_f1','exact_facts']}
    count = sum(r['code'] for r in part)
    print(n, metrics, count)
    page += f'<tr><td>{n}</td>'+''.join(f'<td>{fmt(v)}</td>' for v in metrics.values())+f'<td>{count}/20</td></tr>'
    data['means'][n] = dict(metrics, codes=count)
main = data['means'][5]
verdict = 'достигнут' if main['rouge_l'] >= 0.30 else 'не достигнут'
page += f"""</table><h3>Основной режим · {fmt(main['rouge_l'])} · порог {verdict}</h3>
<p>ROUGE-L учитывает порядок слов, F1 слов учитывает их совпадение без порядка, BERTScore оценивает сходство по контексту. Точные фразы показывают долю из 40 совпадений кода и формулировки статуса. Перефразирование может снижать этот показатель.</p>
<p>В каждой из четырёх категорий по пять диалогов. Обращения синтетические, с повторяющимися репликами. Результат относится к этим сценариям. Длинные цепочки с разбиением на части проверялись отдельно. Оценки участников относятся к прежнему набору.</p></section>
<h2>Проверка по обращениям</h2>"""
labels = dict(problem='Проблема',actions_taken='Действия',current_status='Состояние',unresolved_questions='Открытые вопросы',escalation_reason='Причина передачи')
for i,c in enumerate(cases,1):
    page += f"""<details><summary>№ {i} · {escape(c['text'].splitlines()[0][8:])}</summary><pre>{escape(c['text'])}</pre>
    <aside><b>Эталон</b><br>{escape(c['reference'])}</aside><div>"""
    for r in rows:
        if r['case']!=i:
            continue
        code = 'Код найден' if r['code'] else 'Код пропущен'
        page += f"""<article><h3>Примеров · {r['shots']}</h3><small>ROUGE-L {fmt(r['rouge_l'])} · {code}</small><hr>"""
        if r['restored']:
            page += '<p>Восстановлено из переписки: ' + escape(', '.join(r['restored'])) + '</p>'
        if r['retried']:
            page += '<p>Повторная генерация</p>'
        for warning in r['warnings']:
            page += '<p>' + escape(warning) + '</p>'
        for key,label in labels.items():
            page += f"<b>{label}</b><p>{escape(r['summary'][key])}</p>"
        page += '</article>'
    page += '</div></details>'
(dest/'control20.html').write_text(page+'</html>',encoding='utf8')
(dest/'control20_scored.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

# Публикуем только полный проверенный набор. Предыдущие версии остаются на диске.
target = root / 'evaluation' / 'control20_v5.json'
temporary = target.with_suffix('.tmp')
temporary.write_bytes((dest/'control20_scored.json').read_bytes())
temporary.replace(target)
