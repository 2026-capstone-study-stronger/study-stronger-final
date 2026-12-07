"""공용 과목·단원·개념 사전의 읽기 전용 개발 라우트. 사용자 데이터는 조회하지 않는다."""

from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from database import connect_db

router = APIRouter(prefix='/dev/catalog', tags=['사전 조회 · 개발용'])


class Subject(BaseModel):
    subjectId: UUID
    code: str
    name: str


class SubjectList(BaseModel):
    items: list[Subject]


class Unit(BaseModel):
    unitId: UUID
    subjectId: UUID
    code: str
    name: str
    parentUnitId: UUID | None
    sortOrder: int


class UnitList(BaseModel):
    items: list[Unit]


class Concept(BaseModel):
    conceptId: str = Field(description='concepts.code의 전역 고정 코드. 내부 UUID가 아니다.')
    unitId: UUID
    name: str
    description: str | None


class ConceptList(BaseModel):
    items: list[Concept]


def not_found(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=404, detail={'errorCode': code, 'message': message})


@router.get('/subjects', response_model=SubjectList)
def list_subjects():
    """활성 과목의 UUID와 고정 코드를 반환한다."""
    with connect_db() as connection:
        rows = connection.execute(
            'SELECT id AS "subjectId", code, name FROM public.subjects '
            'WHERE is_active ORDER BY code'
        ).fetchall()
    return {'items': rows}


@router.get('/subjects/{subject_id}/units', response_model=UnitList)
def list_units(subject_id: UUID):
    """활성 과목의 활성 단원을 평면 목록으로 반환한다. 계층은 parentUnitId로 표현한다."""
    with connect_db() as connection:
        # 존재 확인과 목록 조회가 같은 DB 사본을 보도록 읽기 전용 트랜잭션을 사용한다.
        with connection.transaction():
            connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            subject = connection.execute(
                'SELECT id FROM public.subjects WHERE id = %s AND is_active', (subject_id,)
            ).fetchone()
            if subject is None:
                raise not_found('SUBJECT_NOT_FOUND', '제공 중인 과목을 찾을 수 없습니다.')
            rows = connection.execute(
                'SELECT id AS "unitId", subject_id AS "subjectId", code, name, '
                'parent_unit_id AS "parentUnitId", sort_order AS "sortOrder" '
                'FROM public.learning_units WHERE subject_id = %s AND is_active '
                'ORDER BY sort_order, code', (subject_id,)
            ).fetchall()
    return {'items': rows}


@router.get('/units/{unit_id}/concepts', response_model=ConceptList)
def list_concepts(unit_id: UUID):
    """단원의 활성 개념을 반환한다. 외부 conceptId에는 concepts.code를 사용한다."""
    with connect_db() as connection:
        with connection.transaction():
            connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            unit = connection.execute(
                'SELECT u.id FROM public.learning_units u '
                'JOIN public.subjects s ON s.id = u.subject_id '
                'WHERE u.id = %s AND u.is_active AND s.is_active', (unit_id,)
            ).fetchone()
            if unit is None:
                raise not_found('UNIT_NOT_FOUND', '제공 중인 단원을 찾을 수 없습니다.')
            rows = connection.execute(
                'SELECT code AS "conceptId", unit_id AS "unitId", name, description '
                'FROM public.concepts WHERE unit_id = %s AND is_active ORDER BY code',
                (unit_id,)
            ).fetchall()
    return {'items': rows}
