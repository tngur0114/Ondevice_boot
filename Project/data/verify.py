from score import load_gold,matches
from pathlib import Path
import json
root=Path(__file__).resolve().parent
def records(name):
 return [json.loads(x) for x in (root/name).read_text(encoding='utf8').splitlines()]
chunks=records('chunks.jsonl')
ids={x['id'] for x in chunks}
assert len(ids)==len(chunks)==74 and records('new_chunks.jsonl')==chunks[66:]
def accept(g,refs,stop=False):
 return matches(g,dict(citations=refs,abstain=stop))
for core in [True,False]:
 rows={x['id']:x for x in load_gold(core)}
 assert len(rows)==(25 if core else 30)
 for q,i in zip(['Q04','Q06','Q07','Q08','Q20'],['EASY12','EASY13','EASY14','ENDH7','ENDH6']):
  assert accept(rows[q],[i])
 for q,g in rows.items():
  groups=json.loads(g['accepted_sets'])
  if not groups:
   assert accept(g,[],True) and not accept(g,['P4'],True) and not accept(g,[])
   continue
  assert accept(g,g['required_ids'].split())
  assert not accept(g,[]) and not accept(g,['UNRELATED'])
  for refs in groups:
   assert set(refs)<=ids and accept(g,refs) and not accept(g,refs,True)
   for i in refs:
    assert not accept(g,list(set(refs)-{i}))
 print('PASS',len(rows),'questions',sum(len(json.loads(g['accepted_sets']))>1 for g in rows.values()),'multi')
