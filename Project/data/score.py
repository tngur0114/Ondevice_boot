"""Score final citation sets. Run python score.py predictions.jsonl [--core]."""
import argparse,csv,json
from pathlib import Path

def matches(gold,p):
    citations=p['citations']
    if type(p['abstain']) is not bool or not isinstance(citations,list) or not all(isinstance(i,str) for i in citations):
        raise ValueError('abstain은 boolean, citations는 문자열 배열이어야 합니다.')
    groups=json.loads(gold['accepted_sets'])
    if not groups:
        return p['abstain'] and not citations
    return not p['abstain'] and any(g and set(g)<=set(citations) for g in groups)

def load_gold(core):
    with Path(__file__).with_name('answers_core.csv' if core else 'answers.csv').open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('file',type=Path)
    parser.add_argument('--core',action='store_true')
    args=parser.parse_args()
    gold=load_gold(args.core)
    rows=[json.loads(s) for s in args.file.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    pred={r['id']:r for r in rows}
    if len(rows)!=len(pred) or set(pred)!={r['id'] for r in gold}:
        raise ValueError('문항 ID 중복, 누락 또는 범위 오류')
    hits=reject=total=0
    for g in gold:
        ok=matches(g,pred[g['id']])
        if json.loads(g['accepted_sets']):
            hits+=ok
            total+=1
        else:
            reject+=ok
        if not ok:print('확인 필요',g['id'],g['accepted_ids'] or '근거 없음')
    print(f'지정 근거 포함 {hits}/{total}, 근거 없음 처리 {reject}/{len(gold)-total}')
if __name__=='__main__':main()
