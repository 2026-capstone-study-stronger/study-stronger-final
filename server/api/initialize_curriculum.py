"""Initialize the immutable curriculum catalog after migrations 011/012. Administrator CLI."""
import json
from pathlib import Path

from curriculum_mapper import Mapper
from database import connect_db

ROOT = Path(__file__).resolve().parent


def initialize(c):
    load = lambda p: json.loads(p.read_text('utf-8'))
    return Mapper(connection=c).initialize(
        load(ROOT / 'data/curriculum_2022/curriculum.json'),
        load(ROOT / 'data/curriculum_mapping/legacy_concepts.json'),
        load(ROOT / 'data/curriculum_mapping/reference_bridge_proposals.json'))


if __name__ == '__main__':
    with connect_db() as c, c.transaction():
        if not c.execute('SELECT rolsuper FROM pg_roles WHERE rolname=current_user').fetchone()['rolsuper']:
            raise ValueError('학습자료 초기화는 관리자 연결로 실행하세요.')
        print(json.dumps(initialize(c), ensure_ascii=False))
