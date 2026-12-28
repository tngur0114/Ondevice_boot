from pathlib import Path
from lxml import html
import csv,re,json,os
os.chdir(Path(__file__).resolve().parent)
def read(k):return Path('raw',k).read_text(encoding='utf-8-sig')
def clean(s):return ' '.join(s.split())
def save(k,rows):
 with open(k+'.csv','w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
data={}
def add(i,section,s):
 assert i not in data and len(s)>0
 data[i]=dict(id=i,text=f'{title} | {section}\n{clean(s)}',metadata=dict(source=title,section=section,url=url,date=date,date_type=typ,agency=org,source_file=k))
org='법제처 국가법령정보센터';typ='시행일'
for seq,title,date,p,nums in [('276291','주택임대차보호법','2026-01-02','H','3 3의2 3의3 4 6 6의2 6의3'),('290113','민사소송법','2026-10-02','C','462 463 464 465 466 467 468 469 470 471 472 473 474')]:
 k=seq+'.html';url='https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq='+seq
 for e in html.fromstring(read(k)).xpath('//div[@class="lawcon"]'):
  s=clean(e.text_content());m=re.match(r'제([0-9의]+)조?(의\d+)?\(',s)
  if not m:continue
  n=m[1]+(m[2] or '')
  if n in nums.split():add(p+n.replace('의','_'),s.split(')')[0]+')',s.split(')',1)[1])
org='법제처 찾기 쉬운 생활법령';typ='작성 기준일';date='2026-11-30'
for k,name,num,sub in [('easy1.htm','임차권등기명령 신청',1,2),('easy3.htm','집행권원의 확보',3,2),('end.htm','주택임대차계약의 종료',1,1)]:
 title='주택임대차 · '+name
 url=f'https://www.easylaw.go.kr/CSP/csp1/lifeLawDetail/getLifeLawDetail.do?csmfldSeq=629&csmfldClsfSeq=3&itrfldNo=5&itritmNo={sub}&itrrlNo={num}#div_lawContent'
 parts={};h=None
 for e in html.fromstring(read(k)).xpath('//p'):
  s=clean(e.text_content())
  if s.startswith('□'):h=None
  elif s.startswith('○') or s.startswith('※ 임차권등기명령신청서 제출'):h=s[1:].split('(')[0].strip();parts[h]=[]
  elif s.startswith('※'):h=None
  elif h and s:parts[h].append(s)
 for j,(h,lines) in enumerate(parts.items(),1):
  if len(' '.join(lines))>20 and (k!='end.htm' or j in (1,2,5,6,7)) and (k!='easy3.htm' or j<=9 or h.startswith('보증금')):
   add(k[0:5].replace('.','').upper()+str(j),h,' '.join(lines))
selected=set(data)
import subprocess
archive={}
def storefile(k,s):
 Path('text',k+'.txt').write_text(s,encoding='utf8')
def pages(f,n):
 r=subprocess.run(['pdftotext','-layout','-enc','UTF-8','raw/'+f,'-'],capture_output=True,check=True)
 pp=r.stdout.decode().strip('\f').split('\f')
 assert len(pp)==n
 return pp
def dump(f,d):
 Path(f+'.jsonl').write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in d.values()),encoding='utf8')
for seq,p,title,date in [('276291','H','주택임대차보호법','2026-01-02'),('290113','C','민사소송법','2026-10-02'),('252747','R','임차권등기명령 절차에 관한 규칙','2023-07-19')]:
 k=('rules' if p=='R' else seq)+'.html'
 url='https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq='+seq
 org='법제처 국가법령정보센터';typ='시행일';lines=[]
 for e in html.fromstring(read(k)).xpath('//div[@class="lawcon"]'):
  s=clean(e.text_content());lines.append(s)
  m=re.match(r'제(\d+(?:의\d+)?)조?(의\d+)?(.*)',s)
  if not m:continue
  i=p+(m[1]+(m[2] or '')).replace('의','_')
  if i not in data:
   label=s.split(')')[0]+')' if ')' in s else s.split()[0]
   add(i,label,s[len(label):].strip() or s)
  archive[i]=data[i]
 storefile(title,'\n\n'.join(lines))
data={i:r for i,r in data.items() if not i.startswith(('H','C')) or i in selected}
for prefix,k,num,title,date,seq in [('L','house.pdf',85,'주택임대차','2026-11-30','629'),('F','fraud.pdf',44,'전세사기 피해자 지원','2026-11-15','1972')]:
 org='법제처 찾기 쉬운 생활법령';typ='작성 기준일'
 pp=pages(k,num)
 storefile('생활법령_'+title,'\f'.join(pp))
 section=''
 for page,t in enumerate(pp,1):
  if page<(5 if prefix=='L' else 4):continue
  url='https://www.easylaw.go.kr/CSP/FileDownload.do?flType=pdf&onhunqnaYn=N&csmfldSeq='+seq+f'#page={page}'
  t=re.sub(r'\s*\d+ / \d+\s*$','',t.replace('찾기 쉬운 생활법령','')).strip()
  j=0
  for block in re.split(r'(?m)(?=^\d\.\d\.\d+\. )',t):
   if not block.strip():continue
   if re.match(r'^\d\.\d\.\d+\. ',block):section=block.splitlines()[0].strip()
   if not section:continue
   s=clean(block)
   while len(s)>20:
    n=len(s)
    if n>1300:
     n=s.rfind('. ',600,1200)+1
     if n<600:n=1100
    j+=1;i=f'{prefix}{page:02}_{j}'
    add(i,section+f' · {page}쪽 ({j})',s[:n]);archive[i]=data[i]
    if not (prefix=='F' and section.startswith(('2.1.2.','2.2.1.','3.3.2.'))):data.pop(i)
    s=s[n:].strip()
k='case.pdf';org='대법원';typ='선고일';title='대법원 2024다326398 임대차보증금 반환';date='2025-04-15'
pp=pages(k,6)
s=' '.join(re.sub(r'\s*\n\s*','',re.sub(r'\s*- \d -\s*$','',t)) for t in pp[3:5])
s=s.split('1) 주택')[1].split('3. 제2 상고이유')[0]
s='주택'+s.replace('주민등록을요건','주민등록을 요건').replace('부 동산','부동산')
a,b=s.split('경매 목적 부동산이 매각된 경우',1);b,c=b.split('2) 위와 같은',1)
for i,h,x,pn in [('P4','대항요건 유지와 소급 회복 여부 · 4쪽',a,4),('P45','선순위 저당권과 매수인의 지위 · 4~5쪽','경매 목적 부동산이 매각된 경우'+b,4),('P5','사안에 대한 판단 · 5쪽','위와 같은'+c,5)]:
 url=f'https://www.scourt.go.kr/sjudge/1744937599039_095319.pdf#page={pn}'
 add(i,h,x);archive[i]=data[i]
storefile('대법원_2024다326398_판시발췌','\n'.join(archive[i]['text'] for i in ['P4','P45','P5']))
dump('archive',archive)
# 검색본만 페이지 경계 보정. 원문 분할본은 그대로 보존한다.
from copy import deepcopy
data=deepcopy(data)
def append_page(i,tail,old,new):
 r=data[i]
 r['metadata']['section']=r['metadata']['section'].replace(old,new)
 r['text']=r['text'].replace(old,new)+tail
append_page('F13_1',data.pop('F14_1')['text'].split('\n')[1],'13쪽','13~14쪽')
prefix,rest=data['F43_1']['text'].split('\n',1)
tail,rest=rest.split('신청 방법',1)
append_page('F42_2',' '+tail.strip(),'42쪽','42~43쪽')
data['F43_1']['text']=prefix+'\n신청 방법'+rest
data['F11_2']['text']=data['F11_2']['text'].removesuffix(' 피해사실의 조사')
data['F12_1']['text']=data['F12_1']['text'].removesuffix(' 2.2. 전세피해지원 프로그램')

# Supplementary paragraphs are selected separately so v2 numbering stays stable.
for ref,start,stop,items in [
 ('EASY12','※ 임차주택의 범위','○ 신청절차',[
  ('EASY19','※ 임차주택의 범위','※ 임차인의 범위'),
  ('EASY110','※ 임차인의 범위','○ 신청절차')]),
 ('EASY32','□ 민사조정 신청','□ 약속어음 공증',[
  ('EASY310','민사조정 신청 · 개념, 신청과 출석','③ 조정의 심리'),
  ('EASY311','민사조정 신청 · 심리와 성립','⑤ 조정에 갈음하는 결정'),
  ('EASY311B','민사조정 신청 · 조정에 갈음하는 결정, 불성립과 소송 이행','□ 소액사건심판 제기'),
  ('EASY312','소액사건심판 제기 · 개념과 청구금액','○ 소액사건의 판단 시기'),
  ('EASY313','소액사건심판 제기 · 판단 시기','□ 약속어음 공증')]),
 ('ENDH2','※ 임대차계약의 해지 방법','□ 임대차 종료의 효과',[
  ('ENDH_NOTICE','※ 임대차계약의 해지 방법 · 내용증명 발송','□ 임대차 종료의 효과')])]:
 meta=data[ref]['metadata']
 k=meta['source_file']
 lines=[clean(e.text_content()) for e in html.fromstring(read(k)).xpath('//p')]
 pos=lines.index(start)
 for i,section,boundary in items:
  end=lines.index(boundary,pos+1)
  body=' '.join(lines[pos:end])
  assert i not in data and len(body)>50
  data[i]=dict(id=i,text=meta['source']+' | '+section+'\n'+body,metadata=dict(meta,section=section))
  pos=end
 assert pos==lines.index(stop)

forms=[dict(id=r[0],title=r[1],url='https://www.data.go.kr/data/15167958/fileData.do',agency='대한법률구조공단',date='2026-09-27',use='서식명 조회 전용') for r in list(csv.reader(read('forms.csv').splitlines()))[1:] if '보증금' in r[1]]
save('forms',forms)
save('sources',[dict(id=i,chars=len(r['text']),**r['metadata']) for i,r in data.items()])
Path('chunks.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in data.values()),encoding='utf8')
choices=json.loads(Path('alternatives.json').read_text(encoding='utf8'))
qa=[]
for n,s in enumerate(Path('questions.txt').read_text(encoding='utf8').splitlines(),1):
 q,ids,a=s.split('|') if '|' in s else (s,'','근거 없음 안내. 수치나 개인 정보를 추정하지 않는다.')
 qid=f'Q{n:02}'
 groups=[x.split() for x in choices.get(qid,[ids] if ids else [])]
 assert all(groups) and all(set(g) for g in groups) and bool(groups)==bool(ids)
 assert not ids or any(set(g)<=set(ids.split()) for g in groups)
 keys=list(dict.fromkeys(i for g in groups for i in g))
 refs=[data[i]['metadata'] for i in keys]
 qa.append(dict(id=qid,question=q,expected=a,required_ids=ids,
  accepted_ids=' OR '.join(' + '.join(g) for g in groups),
  accepted_sets=json.dumps(groups,ensure_ascii=False),
  sources=' / '.join(i+' '+r['source']+' '+r['section'] for i,r in zip(keys,refs)),
  links=' '.join(r['url'] for r in refs)))
assert set(choices)<={r['id'] for r in qa}
assert len(data)>47 and len(forms)==2 and len(qa)==30 and sum(bool(r['required_ids']) for r in qa)==25
assert len({r['text'] for r in data.values()})==len(data)
assert not re.search(r'�|\d{6}-\d{7}|010-\d{4}-\d{4}|@|<script',Path('chunks.jsonl').read_text(encoding='utf8'))
save('answers',qa)
save('test',[dict(id=r['id'],question=r['question']) for r in qa])
print('PASS',len(data),len(forms),len(qa))
save('archive_sources',[dict(id=i,chars=len(r['text']),**r['metadata']) for i,r in archive.items()])
save('answers_core',qa[:25])
save('test_core',[dict(id=r['id'],question=r['question']) for r in qa[:25]])
assert len(archive)==776 and len(data)==74 and len({r['metadata']['source'].split(' · ')[0] for r in data.values()})==6
new_ids=['EASY19','EASY110','EASY310','EASY311','EASY311B','EASY312','EASY313','ENDH_NOTICE']
dump('new_chunks',{i:data[i] for i in new_ids})
