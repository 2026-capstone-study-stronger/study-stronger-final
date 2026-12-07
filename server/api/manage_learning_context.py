"""Trusted operator import/reclassification. Never exposed as a student HTTP route."""
import argparse
import json
from pathlib import Path
from uuid import UUID

from database import connect_db
from learning_context import begin_classification,store_classification


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--owner',required=True,type=UUID)
    parser.add_argument('--submission',required=True,type=UUID)
    parser.add_argument('--transcription-version',required=True,type=UUID)
    parser.add_argument('--request-id',required=True,type=UUID)
    parser.add_argument('--model',required=True)
    parser.add_argument('--prompt-version',required=True)
    parser.add_argument('--job',type=UUID)
    parser.add_argument('--evaluation',type=UUID)
    parser.add_argument('--input',type=Path,help='raw learning-context-v1 JSON; omit to enqueue a new classification')
    args=parser.parse_args()
    with connect_db() as c,c.transaction():
        row=begin_classification(c,args.owner,args.submission,args.transcription_version,args.request_id,
            model=args.model,prompt_version=args.prompt_version,job_id=args.job,evaluation_id=args.evaluation)
        if args.input:
            row=store_classification(c,args.owner,row['id'],json.loads(args.input.read_text(encoding='utf-8')))
        print(json.dumps({'classificationId':str(row['id']),'version':row['version_no'],'status':row['status'],'errors':row['errors']},ensure_ascii=False))


if __name__=='__main__':main()
