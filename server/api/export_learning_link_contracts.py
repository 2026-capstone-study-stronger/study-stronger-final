"""Export/check the actual server's AI schemas and complete OpenAPI, offline."""
import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator,FormatChecker

from learning_ai import GradeOutput
from learning_context import LearningClassification
from main import app

ROOT=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    outputs={}
    for name,model in (('learning_context',LearningClassification),('recall_grading',GradeOutput)):
        schema={'$schema':'https://json-schema.org/draft/2020-12/schema','$id':f'{name}.v1',**model.model_json_schema()}
        Draft202012Validator.check_schema(schema)
        example=ROOT/'contracts/learning_link'/f'{name}.example.json'
        Draft202012Validator(schema,format_checker=FormatChecker()).validate(json.loads(example.read_text(encoding='utf-8')))
        outputs[ROOT/'contracts/learning_link'/f'{name}.schema.json']=schema
    api=app.openapi()
    def check_references(node):
        if isinstance(node,dict):
            ref=node.get('$ref','')
            if ref.startswith('#/'):
                target=api
                for part in ref[2:].split('/'):
                    target=target[part.replace('~1','/').replace('~0','~')]
            for value in node.values():check_references(value)
        elif isinstance(node,list):
            for value in node:check_references(value)
    check_references(api)
    outputs[ROOT/'docs/api/LEARNING_LINK_API.openapi.json']=api
    mismatches=[]
    for path,value in outputs.items():
        content=json.dumps(value,ensure_ascii=False,indent=2)+'\n'
        if args.check:
            if not path.is_file() or path.read_text(encoding='utf-8')!=content:
                mismatches.append(str(path.relative_to(ROOT)))
        else:path.write_text(content,encoding='utf-8')
    if mismatches:
        raise SystemExit('Stale contracts: '+', '.join(mismatches))
    print('PASS: AI schema/examples, OpenAPI references and '+('current snapshots' if args.check else 'export'))


if __name__=='__main__':main()
