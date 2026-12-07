"""Synthetic v010-only HTTPS acceptance probe. Never prints tokens or raw AI answers."""
from collections import Counter
import io
import json
import os
from pathlib import Path
import time
from uuid import UUID,uuid4

import httpx
from PIL import Image,ImageDraw,ImageFont
import psycopg
from psycopg.rows import dict_row

BASE='https://v010.15-134-69-148.sslip.io/api/v1'
ARTIFACTS=Path('/home/ubuntu/study-stronger-server/backups/recall-bank-20261116')
SOCKET='/home/ubuntu/study-stronger-server/backups/deployments/v010-team-test-20261113/.pg-socket'


def checked(response,status=200):
    if response.status_code!=status:
        raise RuntimeError(f'HTTP_{response.status_code}_EXPECTED_{status}')
    return response.json()


def admin():
    return psycopg.connect(host=SOCKET,port=5433,dbname='study_rpg_v010',user='ubuntu',
                           autocommit=True,row_factory=dict_row)


def poll(client,path,states,seconds=300):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        data=checked(client.get(path))
        if data['status'] in states:return data
        time.sleep(2)
    raise TimeoutError('TEST_POLL_LIMIT')


def save_private(name,data):
    path=ARTIFACTS/name
    path.touch(mode=0o600,exist_ok=True);os.chmod(path,0o600)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2))


def synthetic_handwritten_image():
    import random
    rng=random.Random(1611)
    image=Image.new('RGB',(1700,1700),'white');draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',36)
    draw.text((70,70),'Synthetic test. Expand (x+1)(x+2).',font=font,fill='black')
    strokes={
      'x':[[(0,.1),(.25,.35),(.65,.95)],[(.65,0),(.35,.55),(0,1)]],
      '1':[[(.1,.2),(.35,0),(.35,1)],[(.05,1),(.65,1)]],
      '2':[[(0,.2),(.1,.02),(.4,-.03),(.65,.12),(.6,.35),(.3,.65),(0,1),(.7,1)]],
      '3':[[(0,.08),(.3,0),(.6,.1),(.65,.28),(.35,.5),(.65,.62),(.65,.83),(.4,1),(0,.95)]],
      '+':[[(0,.5),(.7,.5)],[(.35,.15),(.35,.85)]],
      '=':[[(0,.35),(.75,.35)],[(0,.7),(.75,.7)]],
      '(':[[(.5,0),(.25,.2),(.1,.5),(.25,.8),(.5,1)]],
      ')':[[(.1,0),(.35,.2),(.5,.5),(.35,.8),(.1,1)]],
    }
    def formula(text,y):
        x=110
        for letter in text:
            size=43 if letter=='²' else 72
            baseline=y-38 if letter=='²' else y+rng.randint(-3,3)
            for stroke in strokes['2' if letter=='²' else letter]:
                points=[(int(x+px*size+rng.uniform(-1.5,1.5)),int(baseline+py*size+rng.uniform(-1.5,1.5))) for px,py in stroke]
                draw.line(points,fill=(35,40,65),width=5,joint='curve')
            x+=size*.9
    for text,y in [('(x+1)(x+2)',270),('=xx+2x+x+2',470),('=x²+2x+x+2',670),('=x²+3x+2',870)]:
        formula(text,y)
    draw.text((90,1100),'Final answer:',font=font,fill='black');formula('x²+3x+2',1200)
    out=io.BytesIO();image.save(out,format='PNG');return out.getvalue()


def main():
    ARTIFACTS.mkdir(mode=0o700,parents=True,exist_ok=True)
    report={'baseUrl':BASE,'syntheticOnly':True,'checks':{},'essayResults':[]}
    with httpx.Client(base_url=BASE,timeout=30) as a,httpx.Client(base_url=BASE,timeout=30) as b:
        ta=checked(a.post('/auth/guest',json={}),201);tb=checked(b.post('/auth/guest',json={}),201)
        save_private('synthetic-test-sessions.json',{'first':ta,'second':tb})
        a.headers['Authorization']='Bearer '+ta['accessToken']
        b.headers['Authorization']='Bearer '+tb['accessToken']
        checked(a.get('/recall-bank/config'))
        questions=[]
        for offset in range(0,480,100):
            questions.extend(checked(a.get('/recall-bank/questions',params={'offset':offset,'limit':100}))['items'])
        assert len(questions)==480
        report['catalogCount']=len(questions);report['byType']=dict(Counter(q['questionType'] for q in questions))
        assert all(q['difficulty'] is None for q in questions)
        assert all('correctAnswer' not in q and 'expectedPoints' not in q and 'explanation' not in q for q in questions)
        report['checks']['questionKeysHidden']=True
        source=checked(a.get(questions[0]['sourceUrl'].removeprefix('/api/v1')))
        assert source['creator']=='Study Stronger 자체 제작'
        report['checks']['provenance']=True
        subject=checked(a.get('/subjects'))['items'][0]['subjectId']
        session=checked(a.post('/sessions',json={'clientRequestId':str(uuid4()),'subjectId':subject}))
        sid=session['sessionId']
        report['sessionId']=sid
        file=checked(a.post('/files',files={'file':('synthetic-polynomial.png',synthetic_handwritten_image(),'image/png')},
                            data={'clientUploadId':str(uuid4())}))
        submission=checked(a.post('/submissions',json={'clientRequestId':str(uuid4()),'sessionId':sid,
            'type':'PROBLEM_SOLVING','inputMethod':'GALLERY','fileIds':[file['fileId']]}),201)
        subid=submission['submissionId'];report['submissionId']=subid
        checked(a.post(f'/submissions/{subid}/evaluate',json={'clientRequestId':str(uuid4())}),202)
        state=poll(a,f'/submissions/{subid}/status',{'WAITING_CONFIRM','COMPLETED','NEEDS_REVIEW','FAILED','REJECTED'})
        if state['status']=='WAITING_CONFIRM':
            tr=checked(a.get(f'/submissions/{subid}/transcription'))
            checked(a.post(f'/submissions/{subid}/transcription/confirm',json={'version':tr['version'],'edits':[],'answers':[]}),202)
            state=poll(a,f'/submissions/{subid}/status',{'COMPLETED','NEEDS_REVIEW','FAILED','REJECTED'})
        report['artifactStatus']=state['status']
        save_private('live-probe-progress.json',report)
        if state['status']!='COMPLETED':
            raise RuntimeError('SYNTHETIC_ARTIFACT_NOT_COMPLETED')
        scope=checked(a.get(f'/recall-bank/sessions/{sid}/concepts'))
        assert scope['conceptCodes']
        request={'clientRequestId':str(uuid4()),'sessionId':sid,'countsByType':{'OX':1,'CHOICE':1,'SHORT':1,'ESSAY':1}}
        attempt=checked(a.post('/recall-bank/attempts',json=request));aid=attempt['recallAttemptId']
        again=checked(a.post('/recall-bank/attempts',json=request));assert again['recallAttemptId']==aid and again['reused']
        report['recallAttemptId']=aid
        assert b.get(f'/recall-bank/attempts/{aid}').status_code==404
        assert b.get(f'/recall-bank/sessions/{sid}/concepts').status_code==404
        with admin() as c:
            pinned={str(row['id']):row['payload'] for row in c.execute(
                'SELECT id,payload FROM public.recall_bank_versions WHERE id=ANY(%s)',
                ([UUID(q['questionVersionId']) for q in attempt['questions']],)).fetchall()}
        answers={'answers':[{'questionNo':q['questionNo'],'answer':pinned[q['questionVersionId']]['correctAnswer']}
                            for q in attempt['questions']]}
        assert b.post(f'/recall-bank/attempts/{aid}/answers',json=answers).status_code==404
        result=checked(a.post(f'/recall-bank/attempts/{aid}/answers',json=answers))
        result=poll(a,f'/recall-bank/attempts/{aid}',{'COMPLETED','NEEDS_REVIEW'})
        assert checked(a.post(f'/recall-bank/attempts/{aid}/answers',json=answers))['reused']
        for q in result['questions']:
            r=q['result']
            if q['questionType']!='ESSAY':assert r['verdict']=='CORRECT'
            else:report['essayResults'].append({'case':'MODEL_ANSWER','verdict':r['verdict'],'score':r['score'],
                                               'model':r.get('gradingModel'),'feedbackKeys':list(r['feedback'])})
        report['checks'].update(allFourTypesSubmitted=True,objectiveAndShortCorrect=True,ownerIsolation=True,idempotency=True)
        for label in ('PARTIAL_EXPLANATION','INCORRECT_EXPLANATION'):
            extra=checked(a.post('/recall-bank/attempts',json={'clientRequestId':str(uuid4()),'sessionId':sid,'countsByType':{'ESSAY':1}}))
            q=extra['questions'][0]
            with admin() as c:
                payload=c.execute('SELECT payload FROM public.recall_bank_versions WHERE id=%s',(UUID(q['questionVersionId']),)).fetchone()['payload']
            answer=(payload['correctAnswer'].split('.')[0]+'.') if label=='PARTIAL_EXPLANATION' else '조건은 필요 없으며, 어떤 수로든 0으로 나누어도 항상 같은 결과가 나옵니다.'
            xid=extra['recallAttemptId']
            checked(a.post(f'/recall-bank/attempts/{xid}/answers',json={'answers':[{'questionNo':1,'answer':answer}]}))
            graded=poll(a,f'/recall-bank/attempts/{xid}',{'COMPLETED','NEEDS_REVIEW'})['questions'][0]['result']
            report['essayResults'].append({'case':label,'verdict':graded['verdict'],'score':graded['score'],'model':graded.get('gradingModel')})
        events=checked(a.get('/recall-bank/observations'))['items']
        assert len(events)==6 and len({e['event_key'] for e in events})==6
        assert all(e['bkt_status']=='NOT_APPLIED' for e in events)
        assert checked(b.get('/recall-bank/observations'))['items']==[]
        report['checks'].update(sixLogicalEvents=True,bktNotApplied=True)
        assert httpx.get(BASE+'/recall-bank/config').status_code==401
        assert b.post('/auth/logout').status_code==204
        assert b.get('/recall-bank/config').status_code==401
        report['checks'].update(unauthenticated401=True,revokedToken401=True)
        with admin() as c:
            report['storedCounts']=c.execute('SELECT (SELECT count(*) FROM public.recall_bank_questions) AS questions,'
                '(SELECT count(*) FROM public.recall_bank_versions WHERE difficulty IS NOT NULL) AS assigned_difficulty,'
                '(SELECT count(*) FROM public.recall_bank_questions WHERE production_public) AS production_public').fetchone()
        report['status']='PASS'
        save_private('live-probe.json',report)
        print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':main()
