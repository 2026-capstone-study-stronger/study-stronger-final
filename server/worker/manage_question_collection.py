"""Back up, restore, migrate and verify private question collections.

No operation runs on application startup. Use --local-admin with sudo on the
database host, or provide COLLECTION_ADMIN_DSN through the environment. Reports
contain counts and fingerprints, never database credentials or question text.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tarfile

from psycopg import sql
from psycopg.types.json import Jsonb

from collection_admin import Administrator
from curriculum_mapper import Mapper
from feature_common import payload_hash
from import_questions import QuestionImport, import_question
from initialize_curriculum import initialize
from question_assets import COLLECTION_OWNER_ID, QuestionAssets, file_hash

ROOT = Path(__file__).resolve().parent
SCHEMAS = ('public', 'question_mapping', 'math_knowledge_2022')
MIGRATIONS = ('011_question_collection.sql', '012_curriculum_mapping.sql')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(Path(path).read_text('utf-8'))


def write_json(path, value):
    path = Path(path)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', 'utf-8')



def table_snapshot(c, baseline=None):
    if baseline is None:
        names = c.execute("SELECT schemaname,tablename FROM pg_tables WHERE schemaname=ANY(%s) "
                          'ORDER BY schemaname,tablename', (list(SCHEMAS),)).fetchall()
        baseline = {}
        for r in names:
            schema, name = r['schemaname'], r['tablename']
            cols = c.execute('SELECT column_name FROM information_schema.columns '
                             'WHERE table_schema=%s AND table_name=%s ORDER BY ordinal_position',
                             (schema, name)).fetchall()
            baseline[schema + '.' + name] = {'columns': [x['column_name'] for x in cols]}
    result = {}
    for name, meta in baseline.items():
        schema, table = name.split('.')
        query = sql.SQL('SELECT to_jsonb(r) AS value FROM (SELECT {} FROM {}.{}) r').format(
            sql.SQL(',').join(map(sql.Identifier, meta['columns'])), sql.Identifier(schema), sql.Identifier(table))
        hashes = sorted(payload_hash(r['value']) for r in c.execute(query))
        result[name] = {'columns': meta['columns'], 'rows': hashes}
    return result


def assert_preserved(c, baseline, *, exact=False):
    current = table_snapshot(c, baseline)
    for name, value in baseline.items():
        before, after = Counter(value['rows']), Counter(current[name]['rows'])
        require(not (before - after), 'Existing rows changed or disappeared: ' + name)
        if exact:
            require(before == after, 'Backup is stale: ' + name)
    return {'tables': len(baseline), 'rows': sum(len(x['rows']) for x in baseline.values())}


def storage_snapshot(storage):
    result = {}
    require(storage.is_dir(), 'Storage directory does not exist.')
    for p in sorted(storage.rglob('*')):
        require(not p.is_symlink(), 'Storage symlinks are not supported by this backup.')
        if p.is_file():
            result[p.relative_to(storage).as_posix()] = {'sha256': file_hash(p), 'bytes': p.stat().st_size}
    return result


def check_storage(storage, baseline):
    for name, meta in baseline.items():
        p = (storage / name).resolve()
        require(p.is_relative_to(storage.resolve()) and p.is_file(), 'Existing storage file missing.')
        require(p.stat().st_size == meta['bytes'] and file_hash(p) == meta['sha256'],
                'Existing storage file changed.')
    return len(baseline)


def create_backup(admin, directory, storage):
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    with admin.connect() as c, c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        snapshot_id = c.execute('SELECT pg_export_snapshot() AS id').fetchone()['id']
        rows = table_snapshot(c)
        with (directory / 'database.dump').open('wb') as out:
            admin.utility('pg_dump', ['--format=custom', '--snapshot=' + snapshot_id], stdout=out)
    with (directory / 'roles.sql').open('wb') as out:
        admin.utility('pg_dumpall', ['--roles-only', '--no-role-passwords'], stdout=out)
    files = storage_snapshot(storage)
    with tarfile.open(directory / 'storage.tar.gz', 'w:gz') as archive:
        archive.add(storage, arcname='storage')
    check_storage(storage, files)
    manifest = {'database': admin.database, 'createdAt': datetime.now(timezone.utc).isoformat(),
                'tables': rows, 'storage': files, 'storageRoot': str(storage),
                'files': {name: file_hash(directory / name)
                          for name in ('database.dump', 'roles.sql', 'storage.tar.gz')}}
    write_json(directory / 'backup.json', manifest)
    verify_backup(admin, directory)
    return {'backup': str(directory), 'tables': len(rows), 'storageFiles': len(files)}


def verify_backup(admin, directory):
    manifest = read_json(directory / 'backup.json')
    for name, digest in manifest['files'].items():
        require(file_hash(directory / name) == digest, 'Backup checksum mismatch: ' + name)
    with (directory / 'database.dump').open('rb') as stream:
        admin.utility('pg_restore', ['--list'], stdin=stream)
    # Reading every member checks the gzip CRC and tar member contents.
    with tarfile.open(directory / 'storage.tar.gz', 'r:gz') as archive:
        restored = {}
        for member in archive:
            if member.isfile():
                f = archive.extractfile(member)
                h = hashlib.sha256()
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
                restored[Path(member.name).relative_to('storage').as_posix()] = {
                    'sha256': h.hexdigest(), 'bytes': member.size}
        require(restored == manifest['storage'], 'Storage archive does not match backup manifest.')
    return manifest


def restore_rehearsal(admin, directory, target):
    require(re.fullmatch(r'collection_rehearsal_[a-z0-9_]+', target) is not None,
            'Restore target must start with collection_rehearsal_.')
    manifest = verify_backup(admin, directory)
    with admin.connect() as c:
        require(not c.execute('SELECT 1 FROM pg_database WHERE datname=%s', (target,)).fetchone(),
                'Restore target already exists; it will not be overwritten.')
        c.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(target)))
    with (directory / 'database.dump').open('rb') as stream:
        admin.utility('pg_restore', ['--exit-on-error', '--dbname=' + target], database=target, stdin=stream)
    with admin.connect(target) as c:
        preserved = assert_preserved(c, manifest['tables'], exact=True)
    return {'restoredDatabase': target, 'preserved': preserved}


def migration_body(value):
    return re.sub(r'^(?:BEGIN|COMMIT);\s*$', '', value, flags=re.MULTILINE)


def migrate(c):
    require(c.execute("SELECT to_regclass('public.ai_pipeline_requests') AS r").fetchone()['r'],
            'Existing migrations through 010 are required.')
    c.execute('CREATE TABLE IF NOT EXISTS public.collection_schema_migrations '
              '(name text PRIMARY KEY,sha256 char(64) NOT NULL,installed_at timestamptz NOT NULL DEFAULT now())')
    c.execute('ALTER TABLE public.collection_schema_migrations OWNER TO study_rpg_owner')
    c.execute('REVOKE ALL ON public.collection_schema_migrations FROM PUBLIC,study_rpg_app')
    applied = []
    paths = [ROOT / 'sql' / name for name in MIGRATIONS]
    paths.append(ROOT / 'data/curriculum_2022/seed_postgresql.sql')
    for p in paths:
        digest = file_hash(p)
        previous = c.execute('SELECT sha256 FROM public.collection_schema_migrations WHERE name=%s', (p.name,)).fetchone()
        if previous:
            require(previous['sha256'].strip() == digest, 'Installed migration checksum differs: ' + p.name)
            continue
        if p.name == 'seed_postgresql.sql':
            require(not c.execute("SELECT to_regnamespace('math_knowledge_2022') AS n").fetchone()['n'],
                    'Existing reference schema needs explicit reconciliation; no overwrite performed.')
        c.execute(migration_body(p.read_text('utf-8')), prepare=False)
        c.execute('INSERT INTO public.collection_schema_migrations(name,sha256) VALUES(%s,%s)', (p.name, digest))
        applied.append(p.name)
    c.execute("SET LOCAL statement_timeout='300s'")
    c.execute('ALTER SCHEMA math_knowledge_2022 OWNER TO study_rpg_owner')
    c.execute('REVOKE ALL ON SCHEMA math_knowledge_2022 FROM PUBLIC,study_rpg_app')
    c.execute('GRANT USAGE ON SCHEMA math_knowledge_2022 TO study_rpg_app')
    for row in c.execute("SELECT relname FROM pg_class JOIN pg_namespace n ON n.oid=relnamespace "
                         "WHERE n.nspname='math_knowledge_2022' AND relkind IN ('r','v')").fetchall():
        name = sql.Identifier('math_knowledge_2022', row['relname'])
        c.execute(sql.SQL('ALTER TABLE {} OWNER TO study_rpg_owner').format(name))
        c.execute(sql.SQL('REVOKE ALL ON {} FROM PUBLIC,study_rpg_app').format(name))
        c.execute(sql.SQL('GRANT SELECT ON {} TO study_rpg_app').format(name))
    initialized = initialize(c)
    mismatch = c.execute("SELECT count(*) AS n FROM question_mapping.qm_concepts m "
                         "LEFT JOIN public.concepts c ON c.code=m.code LEFT JOIN public.learning_units u ON u.id=c.unit_id "
                         "WHERE m.namespace='SERVICE' AND (c.id IS NULL OR c.name<>m.name OR u.code<>m.unit_code)").fetchone()['n']
    require(mismatch == 0, 'Existing service concepts differ from reference catalog.')
    return {'applied': applied, 'catalog': initialized}


def load_collection(file, inventory, assets_root, storage, manifest):
    data = read_json(file)
    require(isinstance(data, list) and 1 <= len(data) <= 1000, 'Expected 1–1000 questions.')
    bodies = [QuestionImport.model_validate(x) for x in data]
    require(len({(b.sourceKey, b.version) for b in bodies}) == len(bodies), 'Duplicate question versions.')
    inventory_rows = read_json(inventory)
    contexts = {r['sourceKey']: r for r in inventory_rows}
    require(len(contexts) == len(inventory_rows) == len(data)
            and set(contexts) == {b.sourceKey for b in bodies}, 'Inventory key mismatch.')
    for b in bodies:
        require(contexts[b.sourceKey]['question'] == b.model_dump(mode='json'), 'Inventory payload mismatch.')
    raw_manifest = read_json(manifest)
    assets = QuestionAssets(assets_root, storage, raw_manifest)
    assets.verify_all()
    for b in bodies:
        for a in b.assets:
            assets.verify(a.file, a.sha256)
        for key in ('questionOriginal', 'explanationOriginal'):
            item = contexts[b.sourceKey].get(key)
            if item:
                assets.verify(item['file'], item['sha256'])
    return bodies, contexts, assets, raw_manifest


def verify_collection(c, bodies, contexts, assets, *, sqlite=None):
    versions = c.execute('SELECT q.source_key,q.source_type,q.source_metadata,q.status,q.exam_source,v.* '
                         'FROM public.questions q JOIN public.question_versions v ON v.question_id=q.id').fetchall()
    by_key = {(r['source_key'], r['version_no']): r for r in versions}
    relations = c.execute('SELECT x.*,a.sha256,a.storage_key,a.byte_size FROM public.question_version_assets x '
                          'JOIN public.file_assets a ON a.id=x.file_asset_id').fetchall()
    by_version = {}
    for r in relations:
        by_version.setdefault(r['question_version_id'], []).append(r)
    expected_sqlite = {}
    if sqlite:
        with sqlite3.connect(Path(sqlite).resolve().as_uri() + '?mode=ro', uri=True) as ref:
            require(ref.execute('PRAGMA integrity_check').fetchone()[0] == 'ok', 'SQLite reference is corrupt.')
            for key, version, state, review, payload, provenance in ref.execute('SELECT * FROM collection_versions'):
                context = json.loads(provenance)
                snapshot = context.pop('question', None)
                parsed = json.loads(payload)
                require(snapshot is None or snapshot == parsed, 'SQLite inventory snapshot differs from its payload.')
                expected_sqlite[(key, version)] = (state, json.loads(review), parsed, context)
            require(set(expected_sqlite) == {(b.sourceKey, b.version) for b in bodies}, 'SQLite reference keys differ.')
            sqlite_assets = {r[0]: (r[1], json.loads(r[2])) for r in ref.execute('SELECT * FROM collection_assets')}
            require(sqlite_assets == {name: (m['sha256'], m) for name, m in assets.entries.items()}, 'SQLite asset manifest differs.')
            sqlite_links = set(ref.execute('SELECT source_key,version,role,position_no,file FROM collection_question_assets'))
    links = 0
    seen_files = set()
    candidate_pairs = set()
    for b in bodies:
        r = by_key.get((b.sourceKey, b.version))
        require(r is not None, 'Imported question version is missing.')
        payload = b.model_dump(mode='json')
        context = {k: v for k, v in contexts[b.sourceKey].items() if k != 'question'}
        require(r['import_payload'] == payload and r['payload_sha256'].strip() == payload_hash(payload), 'Stored import differs.')
        require(r['collection_provenance'] == context, 'Stored provenance differs.')
        require(r['review'] == payload['review'] and r['status'] == b.status, 'Review/status differs.')
        require(r['source_metadata'] == b.sourceMetadata and r['source_type'] == b.sourceType and r['exam_source'] == b.examSource,
                'Source metadata differs.')
        require(r['prompt_text'] == b.prompt and r['choices'] == payload['choices']
                and r['answer_spec'] == {'value': b.correctAnswer} and r['explanation'] == b.explanation, 'Stored question content differs.')
        require(r['correct_rate_source'] == b.correctRateSource and r['correct_rate_source_url'] == b.correctRateSourceUrl
                and r['ai_difficulty_estimate'] == b.aiDifficultyEstimate and r['type_code'] == b.typeCode
                and r['type_name_raw'] == b.typeNameRaw and r['misconception_ids'] == b.misconceptionIds, 'Classification/statistic provenance differs.')
        rate = r['source_correct_rate']
        require((rate is None and b.correctRate is None) or
                (rate is not None and b.correctRate is not None and abs(float(rate) - b.correctRate) < 1e-6), 'Observed correct rate differs.')
        require(r['content_mode'] == context['contentMode'] and r['text_transcription_pending'] == context['textTranscriptionPending']
                and r['explanation_origin'] == context.get('explanationOrigin'), 'Transcription provenance differs.')
        expected = {(a.role, i, a.file, a.sha256) for i, a in enumerate(b.assets, 1)}
        for key, role in [('questionOriginal', 'QUESTION_SOURCE'), ('explanationOriginal', 'EXPLANATION_SOURCE')]:
            a = context.get(key)
            if a:
                expected.add((role, 1, a['file'], a['sha256']))
        actual = {(a['role'], a['position_no'], a['original_path'], a['sha256'].strip()) for a in by_version.get(r['id'], [])}
        require(actual == expected, 'Question asset order/link/hash differs.')
        links += len(actual)
        if sqlite:
            require(expected_sqlite[(b.sourceKey, b.version)] == (b.status, payload['review'], payload, context), 'SQLite version differs.')
            for role, pos, name, digest in expected:
                require((b.sourceKey, b.version, role, pos, name) in sqlite_links, 'SQLite asset link differs.')
        codes = c.execute('SELECT c.code FROM public.question_version_concepts x JOIN public.concepts c ON c.id=x.concept_id '
                          'WHERE x.question_version_id=%s', (r['id'],)).fetchall()
        require({x['code'] for x in codes} == set(b.conceptCodes), 'Service concept links differ.')
        job = c.execute('SELECT j.id,o.state FROM question_mapping.qm_jobs j '
                        'JOIN question_mapping.qm_server_outbox o ON o.question_version_id=%s '
                        'WHERE j.source_key=%s AND j.version=%s', (str(r['id']), b.sourceKey, b.version)).fetchone()
        require(job and job['state'] == 'DONE', 'Mapping/outbox link is missing.')
        candidates = c.execute('SELECT concept_code FROM question_mapping.qm_question_concepts WHERE job_id=%s', (job['id'],)).fetchall()
        require({x['concept_code'] for x in candidates} == set(b.conceptCodes), 'Mapping concept candidates differ.')
        candidate_pairs.update((b.sourceKey, b.version, x['concept_code']) for x in candidates)
        require(not r['delivery_ready'] if b.assets or context['textTranscriptionPending'] else True,
                'Image or pending question unexpectedly marked deliverable.')
    registry = {r['id']: r for r in c.execute("SELECT * FROM public.file_assets WHERE asset_kind='QUESTION_ASSET'")}
    owner = c.execute('SELECT status FROM public.users WHERE id=%s', (COLLECTION_OWNER_ID,)).fetchone()
    require(owner and owner['status'] == 'DISABLED', 'Collection archive owner is not disabled.')
    require(not c.execute('SELECT 1 FROM public.auth_identities WHERE user_id=%s', (COLLECTION_OWNER_ID,)).fetchone(),
            'Collection archive owner has a login identity.')
    for item in assets.checked.values():
        target = assets.storage / item['storage_key']
        require(target.is_file() and target.stat().st_size == item['byte_size'] and file_hash(target) == item['sha256'],
                'Stored private asset differs.')
        r = registry.get(item['id'])
        require(r and r['owner_id'] == COLLECTION_OWNER_ID and r['visibility'] == 'PRIVATE' and r['status'] == 'READY'
                and r['storage_key'] == item['storage_key'] and r['sha256'].strip() == item['sha256']
                and r['byte_size'] == item['byte_size'] and r['mime_type'] == item['mime_type']
                and r['page_count'] == item['page_count'], 'Stored asset registry differs.')
        seen_files.add(item['id'])
    if sqlite:
        require(len(sqlite_links) == links, 'SQLite asset link count differs.')
        with sqlite3.connect(Path(sqlite).resolve().as_uri() + '?mode=ro', uri=True) as ref:
            pairs = set(ref.execute('SELECT j.source_key,j.version,x.concept_code FROM qm_question_concepts x JOIN qm_jobs j ON j.id=x.job_id'))
            require(pairs == candidate_pairs, 'SQLite mapping candidates differ.')
    invalid = c.execute("SELECT count(*) AS n FROM pg_constraint WHERE contype='f' AND NOT convalidated "
                        "AND connamespace IN (SELECT oid FROM pg_namespace WHERE nspname=ANY(%s))", (list(SCHEMAS),)).fetchone()['n']
    require(invalid == 0, 'Unvalidated foreign keys remain.')
    writable = c.execute("SELECT count(*) AS n FROM information_schema.role_table_grants WHERE grantee='study_rpg_app' "
                         "AND table_schema IN ('question_mapping','math_knowledge_2022') AND privilege_type<>'SELECT'").fetchone()['n']
    require(writable == 0, 'Application can write reference/mapping data.')
    catalog = read_json(ROOT / 'data/curriculum_2022/curriculum.json')
    catalog_counts = {}
    for table in ('courses', 'units', 'standards', 'knowledge_groups', 'concepts', 'unit_guides'):
        count = c.execute(sql.SQL('SELECT count(*) AS n FROM {}').format(
            sql.Identifier('math_knowledge_2022', table))).fetchone()['n']
        require(count == len(catalog[table]), 'Reference catalog count differs: ' + table)
        catalog_counts[table] = count
    return {'questions': len(bodies), 'sourceStatuses': dict(Counter(b.status for b in bodies)),
            'assetPaths': len(assets.checked), 'uniqueStoredAssets': len(seen_files), 'assetLinks': links,
            'conceptLinks': sum(len(b.conceptCodes) for b in bodies),
            'transcriptionPending': sum(contexts[b.sourceKey]['textTranscriptionPending'] for b in bodies),
            'sqliteMatched': bool(sqlite), 'curriculum': catalog_counts, 'mapping': Mapper(connection=c).summary()}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', default='study_rpg')
    parser.add_argument('--local-admin', action='store_true')
    sub = parser.add_subparsers(dest='operation', required=True)
    p = sub.add_parser('backup'); p.add_argument('--directory', type=Path, required=True); p.add_argument('--storage', type=Path, required=True)
    p = sub.add_parser('restore-rehearsal'); p.add_argument('--backup', type=Path, required=True); p.add_argument('--target', required=True)
    for operation in ('apply', 'verify'):
        p = sub.add_parser(operation)
        for flag in ('file', 'inventory', 'assets-root', 'storage', 'manifest', 'backup'):
            p.add_argument('--' + flag, type=Path, required=True)
        p.add_argument('--sqlite', type=Path)
        p.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    admin = Administrator(args.database, args.local_admin)
    if args.operation == 'backup':
        result = create_backup(admin, args.directory.resolve(), args.storage.resolve())
    elif args.operation == 'restore-rehearsal':
        result = restore_rehearsal(admin, args.backup.resolve(), args.target)
    else:
        baseline = verify_backup(admin, args.backup.resolve())
        require(baseline['database'] == args.database or args.database.startswith('collection_rehearsal_'), 'Backup targets another database.')
        bodies, contexts, assets, manifest = load_collection(args.file, args.inventory, args.assets_root, args.storage.resolve(), args.manifest)
        with admin.connect() as c, c.transaction():
            c.execute("SET LOCAL lock_timeout='5s'")
            c.execute("SET LOCAL statement_timeout='300s'")
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended('collection-migration-import',0))")
            assert_preserved(c, baseline['tables'])
            check_storage(args.storage, baseline['storage'])
            if args.operation == 'apply':
                if not c.execute("SELECT to_regclass('public.collection_schema_migrations') AS r").fetchone()['r']:
                    assert_preserved(c, baseline['tables'], exact=True)
                schema = migrate(c)
                assets.register_all(c)
                input_digest = payload_hash([b.model_dump(mode='json') for b in bodies])
                previous = c.execute('SELECT * FROM public.question_collection_batches WHERE input_sha256=%s', (input_digest,)).fetchone()
                require(not previous or (previous['inventory_sha256'].strip() == payload_hash(contexts) and previous['manifest'] == manifest),
                        'Batch provenance changed.')
                c.execute('INSERT INTO public.question_collection_batches(input_sha256,inventory_sha256,manifest) VALUES(%s,%s,%s) '
                          'ON CONFLICT DO NOTHING', (input_digest, payload_hash(contexts), Jsonb(manifest)))
                for b in sorted(bodies, key=lambda x: (x.sourceKey, x.version)):
                    import_question(c, b, inventory=contexts[b.sourceKey], assets=assets, mapping=True)
            result = verify_collection(c, bodies, contexts, assets, sqlite=args.sqlite)
            result['preserved'] = assert_preserved(c, baseline['tables'])
            result['preservedStorageFiles'] = check_storage(args.storage, baseline['storage'])
            if args.operation == 'apply':
                result['schema'] = schema
            result.update(database=args.database, backup=str(args.backup), operation=args.operation,
                          checkedAt=datetime.now(timezone.utc).isoformat())
        write_json(args.report, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
