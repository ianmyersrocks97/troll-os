"""Compare reported critical matches to the public Debian tracker, as data only."""
import sys,json,re,html,datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fetch import guard,out,sha,get,save
guard()
d=out/'meta1'
lock=json.loads((d/'locks2.json').read_bytes())
items=json.loads((d/'scan1/pantheon.findings.json').read_bytes())
report={}
for id in sorted(set(i['id'] for i in items if i['severity']=='Critical')):
 assert re.fullmatch('CVE-2026-[0-9]{4,7}',id)
 url='https://security-tracker.debian.org/tracker/'+id
 data=report[id]=dict(url=url,matched={i['package']:lock['packages'][i['package']]['Version'] for i in items if i['id']==id})
 try:
  text=get(url,400000);data['page_sha256']=sha(text)
  # Retain only current suite status tables, no exploit narratives.
  rows=[re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',s))).strip() for s in re.findall(r'<tr[^>]*>(.*?)</tr>',text.decode(),re.S)]
  data['rows']=[s[:155] for s in rows if 'trixie' in s and len(s)<220]
 except Exception as e:data['error']=str(e)[:80]
 print(id,data.get('rows',data.get('error')))
save(d/sys.argv[1],json.dumps(dict(retrieved=datetime.datetime.now(datetime.timezone.utc).isoformat(),checks=report),indent=2).encode())
