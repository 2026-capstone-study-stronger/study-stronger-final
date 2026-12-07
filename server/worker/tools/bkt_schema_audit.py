"""Compare migration structure and runtime grants, without reading user rows."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def migration_tables():
    paths = [ROOT/'sql'/name for name in ('014_learning_context_recall_review.sql','016_detailed_feedback.sql','017_learner_model.sql','20261116_recall_bank.sql')]
    tables = set()
    for path in paths:
        tables.update(re.findall(r'CREATE TABLE ([a-z_]+\.[a-z_]+)',path.read_text()))
    return sorted(tables)


def snapshot(c, *, table_names=None):
    result = {}
    for name in table_names or [*migration_tables(),'public.users','public.recall_attempts']:
        schema,table = name.split('.')
        columns = c.execute('SELECT a.attname,format_type(a.atttypid,a.atttypmod) AS type,a.attnotnull,'
            'pg_get_expr(d.adbin,d.adrelid) AS default_expr FROM pg_attribute a '
            'LEFT JOIN pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum '
            'WHERE a.attrelid=to_regclass(%s) AND a.attnum>0 AND NOT a.attisdropped ORDER BY a.attname',(name,)).fetchall()
        if table=='users':
            columns=[x for x in columns if x['attname'].startswith(('math_','school_math_','mock_math_','csat_math_'))]
        elif table=='recall_attempts':
            columns=[x for x in columns if x['attname'].startswith('grading_') or x['attname'] in ('learning_policy_id','request_sha256')]
        constraints=c.execute('SELECT contype,pg_get_constraintdef(oid) AS definition FROM pg_constraint '
            'WHERE conrelid=to_regclass(%s) ORDER BY contype,pg_get_constraintdef(oid)',(name,)).fetchall()
        # Only redundant text/varchar casts are equivalent. Preserve every
        # boolean grouping parenthesis, FK and operator for exact comparison.
        for constraint in constraints:
            expression=constraint['definition'].replace('::character varying','::text')
            expression=re.sub(r"\(('(?:[^']|'')*')::text\)::text",r"\1::text",expression)
            expression=re.sub(r"\((ARRAY\[[^\]]*\])\)::text\[\]",r"\1",expression)
            constraint['definition']=expression
        if table=='users':
            constraints=[x for x in constraints if 'math_grade' in x['definition']]
        elif table=='recall_attempts':
            constraints=[x for x in constraints if 'grading_' in x['definition'] or 'learning_policy_id' in x['definition'] or 'UNIQUE (owner_id, session_id, id)' in x['definition']]
        grants=[]
        for col in columns:
            grants.append({'column':col['attname'],**{op:c.execute('SELECT has_column_privilege(%s,%s,%s,%s) AS p',
                ('study_rpg_app',name,col['attname'],op)).fetchone()['p'] for op in ('SELECT','INSERT','UPDATE')}})
        permissions={op:c.execute('SELECT has_table_privilege(%s,%s,%s) AS p',('study_rpg_app',name,op)).fetchone()['p']
                     for op in ('SELECT','INSERT','UPDATE','DELETE')}
        result[name]={'columns':columns,'constraints':constraints,'columnGrants':grants,'tableGrants':permissions}
    return result


def compare(reference,actual):
    errors=[]
    for name,expected in reference.items():
        current=actual.get(name,{})
        for part in ('columns','constraints','columnGrants'):
            for item in expected[part]:
                if item not in current.get(part,[]):errors.append(f'{name}: {part}: {item}')
        if expected['tableGrants'] != current.get('tableGrants'):errors.append(f'{name}: tableGrants differs')
    return errors
