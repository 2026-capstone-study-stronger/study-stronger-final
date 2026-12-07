"""Durable per-answer AI leases; external calls run outside DB transactions."""
from contextlib import contextmanager
import threading
from uuid import uuid4

from database import connect_db
from recall_bank_grading import grade_essay,review_result
from recall_bank_service import save_grade,update_attempt_status
from service_auth import usable_user
from auth_verifier import auth_env


@contextmanager
def heartbeat(item,settings,factory,enabled):
    stop=threading.Event()
    def renew():
        while not stop.wait(settings.lease_seconds/3):
            try:
                with factory() as c:
                    row=c.execute('UPDATE public.recall_bank_items SET lease_expires_at=clock_timestamp()+(%s*interval \'1 second\') '
                        "WHERE owner_id=%s AND id=%s AND grading_status='RUNNING' AND lease_token=%s "
                        'AND lease_expires_at>clock_timestamp() RETURNING id',
                        (settings.lease_seconds,item['owner_id'],item['id'],item['lease_token'])).fetchone()
                    if not row:return
            except Exception:return
    thread=threading.Thread(target=renew,daemon=True) if enabled else None
    if thread:thread.start()
    try:yield
    finally:
        stop.set()
        if thread:thread.join(timeout=6)


def run_recall_once(c,client,settings,*,connection_factory=connect_db,use_heartbeat=True):
    if auth_env('RECALL_BANK_ENABLED','false')!='true':
        return False
    if not c.execute("SELECT to_regclass('public.recall_bank_items') AS t").fetchone()['t']:
        return False
    with c.transaction():
        item=c.execute("SELECT * FROM public.recall_bank_items WHERE grading_status='QUEUED' OR "
            "(grading_status='RUNNING' AND lease_expires_at<=clock_timestamp()) "
            'ORDER BY answered_at,id FOR UPDATE SKIP LOCKED LIMIT 1').fetchone()
        if not item:return False
        item=c.execute("UPDATE public.recall_bank_items SET grading_status='RUNNING',lease_token=%s,"
            "lease_expires_at=clock_timestamp()+(%s*interval '1 second'),claim_count=claim_count+1 "
            'WHERE owner_id=%s AND id=%s RETURNING *',
            (uuid4(),settings.lease_seconds,item['owner_id'],item['id'])).fetchone()
        version=c.execute('SELECT payload,concept_id FROM public.recall_bank_versions WHERE id=%s',
                          (item['question_version_id'],)).fetchone()
        item.update(version)
    user=c.execute('SELECT *,clock_timestamp() AS now FROM public.users WHERE id=%s',(item['owner_id'],)).fetchone()
    with heartbeat(item,settings,connection_factory,use_heartbeat):
        if not usable_user(user,user['now']) or item['claim_count']>settings.max_job_claims:
            result=review_result(item['payload'],'OWNER_OR_RETRY_LIMIT')
        else:
            result=grade_essay(item['payload'],item['student_answer'],client,settings.repo)
        with c.transaction():
            # Same lock order as submission/regrade avoids attempt-item deadlocks.
            c.execute('SELECT id FROM public.recall_bank_attempts WHERE owner_id=%s AND id=%s FOR UPDATE',
                      (item['owner_id'],item['attempt_id']))
            current=c.execute('SELECT *,clock_timestamp() AS now FROM public.recall_bank_items '
                              'WHERE owner_id=%s AND id=%s FOR UPDATE',(item['owner_id'],item['id'])).fetchone()
            if (current['grading_status']!='RUNNING' or current['lease_token']!=item['lease_token']
                    or current['lease_expires_at']<=current['now']):
                return True
            item['current_revision']=current['current_revision']
            save_grade(c,item,result)
            update_attempt_status(c,item['owner_id'],item['attempt_id'])
    return True


def main():
    import argparse
    import time
    from worker_config import worker_settings,load_adapter,make_worker_client
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once',action='store_true')
    args=parser.parse_args()
    settings=worker_settings()
    if not settings.enabled or settings.mock or not settings.key:
        raise SystemExit('A live, explicitly enabled AI worker is required.')
    client=make_worker_client(load_adapter(settings.repo),settings)
    while True:
        try:
            with connect_db() as c:
                worked=run_recall_once(c,client,settings)
        except Exception:
            worked=False
        if args.once:return
        if not worked:time.sleep(2)


if __name__=='__main__':main()
