"""Authenticated read access to the current user's estimated concept mastery."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query

from auth_api import private_response

from database import connect_db
from learner_model import PgStore, engine, installed, settings, sync_profile
from service_auth import CurrentUser
from source_storage import fail

router = APIRouter(prefix='/api/v1/me/mastery', tags=['개념 학습도'],dependencies=[Depends(private_response)])


@router.get('')
def get_mastery(user: CurrentUser, courseCode: str | None = Query(default=None,max_length=64),
                unitCode: str | None = Query(default=None,max_length=64)):
    with connect_db() as c:
        if not installed(c):
            fail(503,'LEARNER_NOT_CONFIGURED','개념 학습도 저장 구조를 먼저 적용하세요.')
        sync_profile(c,user['id'])
        with c.transaction():
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            state = PgStore(c,user['id']).get()
            config,params = settings(c)
            now = c.execute('SELECT clock_timestamp() AS n').fetchone()['n']
            rows = c.execute('SELECT pc.code,pc.name,u.code AS unit_code,u.name AS unit_name,m.code AS course_code '
                'FROM public.concepts pc JOIN public.learning_units u ON u.id=pc.unit_id '
                'JOIN public.learning_units m ON m.id=u.parent_unit_id '
                'JOIN public.learner_concept_params p ON p.concept_code=pc.code '
                'WHERE pc.is_active AND u.is_active AND m.is_active ORDER BY m.sort_order,u.sort_order,pc.code').fetchall()
            items,units = [],{}
            for row in rows:
                if (courseCode and row['course_code']!=courseCode) or (unitCode and row['unit_code']!=unitCode):
                    continue
                p,n = engine().mastery(state,row['code'],now.timestamp(),params)
                stored = state.concepts.get(row['code'])
                items.append({'conceptCode':row['code'],'name':row['name'],'unitCode':row['unit_code'],'courseCode':row['course_code'],
                    'mastery':round(p,6),'observations':n,'estimatedOnly':n==0,'source':stored.source if stored else 'DEFAULT',
                    'lastObservedAt':None if not stored or not n else datetime.fromtimestamp(stored.updatedAt,timezone.utc),
                    'slips':stored.slips if stored else 0})
                unit = units.setdefault(row['unit_code'],{'unitCode':row['unit_code'],'name':row['unit_name'],
                    'courseCode':row['course_code'],'conceptCount':0,'observedConceptCount':0,'observations':0,'_total':0.0})
                unit['conceptCount']+=1;unit['observedConceptCount']+=int(n>0);unit['observations']+=n;unit['_total']+=p
            for unit in units.values():
                unit['mastery']=round(unit.pop('_total')/unit['conceptCount'],6)
            return {'modelVersion':config['model_version'],'paramsVersion':config['params_version'],
                    'difficultyAdjusted':True,'answerFormatAdjusted':True,'asOf':now,'items':items,'units':list(units.values())}


@router.get('/events')
def get_events(user: CurrentUser, limit: int = Query(default=50,ge=1,le=100),offset: int = Query(default=0,ge=0)):
    with connect_db() as c:
        if not installed(c):
            fail(503,'LEARNER_NOT_CONFIGURED','개념 학습도 저장 구조를 먼저 적용하세요.')
        rows=c.execute('SELECT id,source_kind,source_id,activity,concept_code,observation,answer_format,mastery_before,mastery_after,'
            'source_type,difficulty_value,difficulty_basis,difficulty_rate,n_choices,learn,parameters,evidence,model_version,params_version,applied_at FROM public.learner_observation_events WHERE owner_id=%s '
            'ORDER BY applied_at DESC,id DESC LIMIT %s OFFSET %s',(user['id'],limit+1,offset)).fetchall()
        return {'items':rows[:limit],'hasMore':len(rows)>limit}
