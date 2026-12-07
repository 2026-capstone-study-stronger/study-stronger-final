"""Explicit synthetic HTTPS acceptance against the app's isolated test server.

Requires --allow-live-writes. Tokens stay only in --state-file (mode 0600).
No grading result is injected: public answers and the real worker confirm results.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import httpx
from dotenv import load_dotenv

BASE='https://v010.15-134-69-148.sslip.io/api/v1'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--allow-live-writes',action='store_true')
parser.add_argument('--environment',required=True)
parser.add_argument('--state-file',type=Path,required=True)
parser.add_argument('--report',type=Path,required=True)
parser.add_argument('--fixture',type=Path)
parser.add_argument('--phase',choices=['start','finish'],required=True)
args=parser.parse_args()
if not args.allow_live_writes:raise SystemExit('Explicit --allow-live-writes required')
load_dotenv(args.environment,override=True)
from database import connect_db,get_settings
assert get_settings().name=='study_rpg_v010' and get_settings().port==5433
state=json.loads(args.state_file.read_text()) if args.state_file.exists() else {}
report=json.loads(args.report.read_text()) if args.report.exists() else {'baseUrl':BASE,'syntheticOnly':True,'checks':[]}

def persist():
 args.state_file.write_text(json.dumps(state,indent=2));os.chmod(args.state_file,0o600)
 args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False,default=str)+'\n')

def check(label,condition=True,**details):
 if not condition:raise AssertionError(label)
 report['checks']=[x for x in report['checks'] if x['check']!=label]
 report['checks'].append({'check':label,'passed':True,**details});persist()
 print('PASS',label,flush=True)

def call(method,path,body=None,*,token=None,expected=200,**kwargs):
 access=token or state.get('accessToken')
 headers={'Authorization':'Bearer '+access} if access else {}
 r=httpx.request(method,BASE+'/'+path,headers=headers,json=body,timeout=45,trust_env=False,**kwargs)
 if r.status_code!=expected:raise AssertionError(f'{method} {path}: {r.status_code}, expected {expected}; error={r.text[:180]}')
 return r.json() if r.content else None

def events():return call('GET','me/mastery/events?limit=100')['items']
def stored(code):
 with connect_db() as c:return c.execute('SELECT * FROM learner_concept_state WHERE owner_id=%s AND concept_code=%s',(state['owner'],code)).fetchone()

if args.phase=='start':
 check('anonymous mastery rejected',httpx.get(BASE+'/me/mastery',timeout=15,trust_env=False).status_code==401)
 if not state:
  for other in (False,True):
   login=call('POST','auth/guest',{},expected=201)
   if not other:state.update(login);state['owner']=login['user']['userId']
   else:state['otherAccessToken']=login['accessToken']
  persist()
 check('guest login and own profile',call('GET','me')['userId']==state['owner'])
 mastery=call('GET','me/mastery')
 check('120 initial estimates',len(mastery['items'])==120 and all(x['estimatedOnly'] for x in mastery['items']))
 for scale,exam in ((5,'SCHOOL'),(9,'SCHOOL'),(9,'MOCK'),(9,'CSAT')):
  call('PATCH','me',{'mathGrade':2,'mathGradeScale':scale,'mathExamType':exam,'mathExamDate':'2026-09-01'})
  check('grade prior '+exam+'/'+str(scale),all(x['source']=='SELF_REPORT' and x['observations']==0 for x in call('GET','me/mastery')['items']))
 call('PATCH','me',{'mathGrade':None})
 check('grade deletion restores unobserved defaults',all(x['source']=='DEFAULT' for x in call('GET','me/mastery')['items']))
 check('priors create no observation',events()==[])
 page=call('GET','questions?limit=10')
 check('existing published question bank loads',bool(page['items']))
 with connect_db() as c:
  question=c.execute("SELECT q.id,v.id AS version_id,v.answer_spec FROM questions q JOIN question_versions v ON v.question_id=q.id "
   "JOIN question_mapping.review_scopes s ON s.question_version_id=v.id JOIN question_mapping.review_scope_concepts x ON x.scope_id=s.id AND x.role='PRIMARY' "
   "JOIN learner_concept_params p ON p.concept_code=x.concept_code WHERE q.status='ACTIVE' AND v.delivery_ready AND "
   "v.version_no=(SELECT max(v2.version_no) FROM question_versions v2 WHERE v2.question_id=q.id) ORDER BY q.source_key LIMIT 1").fetchone()
 assert question
 state['questionId']=str(question['id'])
 def newrun():return call('POST','question-runs',{'clientRequestId':str(uuid4()),'questionIds':[state['questionId']]})
 run=newrun();state['runId']=run['runId'];state['itemId']=run['items'][0]['itemId'];persist()
 with connect_db() as c:
  ctx=c.execute('SELECT * FROM learner_assessment_contexts WHERE item_id=%s AND owner_id=%s',(state['itemId'],state['owner'])).fetchone()
 state['conceptCode']=ctx['primary_concept'];assert state['conceptCode'];persist()
 body={'answers':[{'itemId':state['itemId'],'answer':question['answer_spec']['value']}]}
 result=call('POST','question-runs/'+state['runId']+'/answers',body)
 check('server confirms bank answer',result['items'][0]['isCorrect'] is True)
 count=len(events());call('POST','question-runs/'+state['runId']+'/answers',body)
 check('duplicate answer changes mastery once',len(events())==count and stored(state['conceptCode'])['observations']==1)
 runs=[newrun(),newrun()]
 def submit(r):return call('POST','question-runs/'+r['runId']+'/answers',{'answers':[{'itemId':r['items'][0]['itemId'],'answer':question['answer_spec']['value']}]})
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(submit,runs))
 check('concurrent real answer requests both retained',all(x['status']=='COMPLETED' for x in results) and stored(state['conceptCode'])['observations']==3)
 prior=stored(state['conceptCode'])
 call('PATCH','me',{'mathGrade':1,'mathGradeScale':9,'mathExamType':'MOCK'})
 call('PATCH','me',{'mathGrade':None})
 check('grade edit/delete preserves observed state',stored(state['conceptCode'])==prior)
 call('GET','question-runs/'+state['runId'],token=state['otherAccessToken'],expected=404)
 check('other account run blocked and own ledger empty',call('GET','me/mastery/events',token=state['otherAccessToken'])['items']==[])
 check('other account own estimates remain separate',all(x['observations']==0 for x in call('GET','me/mastery',token=state['otherAccessToken'])['items']))
 refresh=call('POST','auth/refresh',{'refreshToken':state['refreshToken']});state.update(refresh);persist()
 check('refresh login preserved',call('GET','me')['userId']==state['owner'])
 subject=next(x for x in call('GET','subjects')['items'] if x['code']=='MATH')
 unit=next(x for x in call('GET','subjects/'+subject['subjectId']+'/units')['items'] if x['code']=='MATH-2022-CAL1-DIFF')
 session=call('POST','sessions',{'clientRequestId':str(uuid4()),'subjectId':subject['subjectId'],'unitId':unit['unitId']})
 state['sessionId']=session['sessionId'];persist()
 assert args.fixture and args.fixture.is_file()
 # The reviewed synthetic picture deliberately calls a local minimum a maximum.
 nochange_count=len(events())
 content=args.fixture.read_bytes()
 r=httpx.post(BASE+'/files',headers={'Authorization':'Bearer '+state['accessToken']},data={'clientUploadId':str(uuid4())},files={'file':('bkt-synthetic-extrema.png',content,'image/png')},timeout=45,trust_env=False)
 assert r.status_code==200,r.status_code
 fid=r.json()['fileId'];state['fileId']=fid;persist()
 original=httpx.get(BASE+'/files/'+fid+'/content',headers={'Authorization':'Bearer '+state['accessToken']},timeout=45,trust_env=False)
 check('upload original bytes preserved',original.content==content)
 sub=call('POST','submissions',{'clientRequestId':str(uuid4()),'sessionId':session['sessionId'],'type':'PROBLEM_SOLVING','inputMethod':'GALLERY','fileIds':[fid]},expected=201)
 state['submissionId']=sub['submissionId'];persist()
 check('file and submission alone add no observation',len(events())==nochange_count)
 state['artifactBefore']=len(events());persist()
 for path in ['files/'+fid,'submissions/'+sub['submissionId']]:call('GET',path,token=state['otherAccessToken'],expected=404)
 check('other account file and submission blocked')
 queued=call('POST','submissions/'+sub['submissionId']+'/evaluate',{'clientRequestId':str(uuid4())},expected=202)
 check('real worker evaluation accepted',queued['status'] in ('QUEUED','PROCESSING'))
else:
 sid=state['submissionId'];deadline=time.monotonic()+300;seen=[]
 while time.monotonic()<deadline:
  status=call('GET','submissions/'+sid+'/status');key=status['status']+'/'+str(status.get('stage'))
  if not seen or seen[-1]!=key:seen.append(key);print('Worker',key,flush=True)
  report['workerStates']=seen;persist()
  if status['status']=='WAITING_CONFIRM':
   tr=call('GET','submissions/'+sid+'/transcription')
   call('POST','submissions/'+sid+'/transcription/confirm',{'version':tr['version'],'edits':[],
     'answers':[{'itemIndex':i,'finalAnswer':'local maximum at (1, -2)'} for i,_ in enumerate(tr['items'])]},expected=202)
  elif status['status'] in ('COMPLETED','NEEDS_REVIEW','FAILED','REJECTED'):break
  time.sleep(3)
 check('real artifact evaluation completed',status['status']=='COMPLETED')
 result=call('GET','submissions/'+sid+'/result');report['artifactGrades']=[i['result']['evaluation']['grade'] for i in result['items']]
 with connect_db() as c:
  artifact=c.execute("SELECT * FROM learner_observation_events WHERE owner_id=%s AND source_kind='EVALUATION'",(state['owner'],)).fetchall()
 check('saved VALID artifact changes mastery',bool(artifact))
 check('AI difficulty source retained',any(x['difficulty_basis']=='AI_ESTIMATE' for x in artifact))
 check('personalized feedback persisted',all(x.get('detailedFeedback') and x['detailedFeedback']['status']=='COMPLETED' and (x['detailedFeedback']['payload'] or {}).get('personalization') for x in result['items']))
 check('original transcription image available',httpx.get(BASE+'/submissions/'+sid+'/pages/1/image',headers={'Authorization':'Bearer '+state['accessToken']},timeout=20,trust_env=False).status_code==200)
 for path in ['submissions/'+sid+'/result','submissions/'+sid+'/transcription']:call('GET',path,token=state['otherAccessToken'],expected=404)
 check('other account evaluation/transcription blocked')
 # Classification may still be finishing after the evaluation.
 for _ in range(30):
  scope=call('GET','sessions/'+state['sessionId']+'/learning-context')
  if scope['concepts']:break
  time.sleep(2)
 check('existing learning classification preserved',bool(scope['concepts']))
 options=call('GET','sessions/'+state['sessionId']+'/recall-options')
 check('existing recall options available',any(x['availableCount'] for x in options['types']))
 recall=call('POST','recalls',{'clientRequestId':str(uuid4()),'sessionId':state['sessionId'],'countsByType':{'CONCEPT_EXPLANATION':1}},expected=201)
 state['recallId']=recall['recallId'];persist()
 before=len(events())
 body={'answers':[{'questionNo':q['questionNo'],'answer':'미분계수는 함수값의 변화량을 입력값의 변화량으로 나눈 차분몫의 극한이다. 도함수는 각 점의 미분계수를 대응시킨 함수이며 부호가 음수에서 양수로 바뀌면 극소이다. 극대는 양수에서 음수로 바뀌는 경우다.'} for q in recall['questions']]}
 call('POST','recalls/'+state['recallId']+'/answers',body)
 for _ in range(80):
  recalled=call('GET','recalls/'+state['recallId']+'/result')
  if recalled['evaluationStatus'] in ('COMPLETED','FAILED'):break
  time.sleep(3)
 check('real recall semantic grading completed',recalled['evaluationStatus']=='COMPLETED')
 report['recallVerdicts']=[q.get('result',{}).get('verdict') for q in recalled['questions']]
 check('confirmed recall produces owned observation',any(e['activity']=='RECALL' for e in events()))
 count=len(events());call('POST','recalls/'+state['recallId']+'/answers',body)
 check('recall resubmission deduplicated',len(events())==count)
 candidates=call('GET','sessions/'+state['sessionId']+'/review-candidates?limit=5')
 check('existing review candidates remain available',candidates['availableCount']>0,available=candidates['availableCount'])
 review=call('POST','question-runs',{'clientRequestId':str(uuid4()),'sessionId':state['sessionId'],'count':1,'difficulty':'ALL'})
 with connect_db() as c:
  answers={str(x['id']):x['answer_spec']['value'] for x in c.execute('SELECT i.id,v.answer_spec FROM assessment_items i JOIN question_versions v ON v.id=i.question_version_id WHERE i.owner_id=%s AND i.run_id=%s',(state['owner'],review['runId'])).fetchall()}
 graded=call('POST','question-runs/'+review['runId']+'/answers',{'answers':[{'itemId':x['itemId'],'answer':answers[x['itemId']]} for x in review['items']]})
 check('server-confirmed review updates mastery',graded['status']=='COMPLETED' and any(e['activity']=='REVIEW' for e in events()))
 check('event ledger retains source/format/difficulty/parameters',all(x['source_type'] and x['parameters'] and x['params_version'] for x in events()))
 call('GET','recalls/'+state['recallId'],token=state['otherAccessToken'],expected=404)
 check('other account recall blocked')
 call('POST','auth/logout',expected=204)
 call('GET','me/mastery',expected=401)
 call('POST','auth/logout',token=state['otherAccessToken'],expected=204)
 call('GET','me/mastery',token=state['otherAccessToken'],expected=401)
 check('logout invalidates both test account tokens')
 report['completedAt']=datetime.now(ZoneInfo('Asia/Seoul')).isoformat();report['allPassed']=True;persist()
 print('HTTPS checks:',len(report['checks']),flush=True)
