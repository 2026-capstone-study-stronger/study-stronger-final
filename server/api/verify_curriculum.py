"""Read-only check of the 003 seed against its JSON catalog. Uses existing .env."""
import json
import sys
from pathlib import Path

import psycopg

from database import DatabaseConfigurationError, connect_db, database_error_message


def verify():
    data = json.loads((Path(__file__).parent / 'data/highschool_math_2022.json').read_text(encoding='utf-8'))
    errors = []
    with connect_db() as connection:
        with connection.transaction():
            connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            subject = connection.execute(
                'SELECT id, is_active FROM public.subjects WHERE code = %s', ('MATH',)
            ).fetchone()
            if not subject or not subject['is_active']:
                return {'status': 'error', 'errors': ['활성 MATH 과목이 없습니다.']}
            unit_rows = connection.execute(
                'SELECT u.id, u.code, u.name, u.sort_order, u.is_active, '
                'parent.code AS parent_code, parent.subject_id AS parent_subject_id '
                'FROM public.learning_units u '
                'LEFT JOIN public.learning_units parent ON parent.id = u.parent_unit_id '
                'WHERE u.subject_id = %s', (subject['id'],)
            ).fetchall()
            units = {u['code']: u for u in unit_rows}
            concepts = {c['code']: c for c in connection.execute(
                'SELECT c.code, c.name, c.description, c.is_active, u.code AS unit_code '
                'FROM public.concepts c JOIN public.learning_units u ON u.id = c.unit_id '
                'WHERE u.subject_id = %s', (subject['id'],)
            ).fetchall()}
            for expected in data['units']:
                actual = units.get(expected['code'])
                if actual is None:
                    errors.append('단원 누락: ' + expected['code'])
                    continue
                if not actual['is_active'] or any(actual[k] != expected[k] for k in ('name', 'parent_code', 'sort_order')):
                    errors.append('단원 내용 불일치: ' + expected['code'])
                if expected['parent_code'] and actual['parent_subject_id'] != subject['id']:
                    errors.append('부모 과목 불일치: ' + expected['code'])
            for expected in data['concepts']:
                actual = concepts.get(expected['code'])
                if actual is None:
                    errors.append('개념 누락: ' + expected['code'])
                elif not actual['is_active'] or any(actual[k] != expected[k] for k in ('name', 'description', 'unit_code')):
                    errors.append('개념 내용 불일치: ' + expected['code'])
    if errors:
        return {'status': 'error', 'errors': errors}
    first = units['MATH-2022-CM1-POLY']
    return {
        'status': 'ok', 'subjectId': str(subject['id']),
        'seedCounts': {'courses': 7, 'majorUnits': 22, 'learningUnits': len(data['units']), 'concepts': len(data['concepts'])},
        'exampleUnit': {'unitId': str(first['id']), 'code': first['code'], 'name': first['name']},
        'conceptsUrl': f'http://127.0.0.1:8000/dev/catalog/units/{first["id"]}/concepts',
        'note': 'seed 범위의 데이터 일치를 검사했습니다. 다른 교육과정의 추가 행은 허용합니다.',
    }


if __name__ == '__main__':
    try:
        result = verify()
    except DatabaseConfigurationError as error:
        result = {'status': 'error', 'message': str(error)}
    except psycopg.Error as error:
        # 접속 문자열이나 비밀번호가 들어갈 수 있는 원본 DB 예외는 출력하지 않는다.
        result = {'status': 'error', 'sqlstate': error.sqlstate, 'message': database_error_message(error)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result['status'] == 'ok' else 1)
