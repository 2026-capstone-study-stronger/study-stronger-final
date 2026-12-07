"""Independent optional math results, with the original single-result API as a projection."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EXAM_PREFIXES = {'SCHOOL': 'school_math', 'MOCK': 'mock_math', 'CSAT': 'csat_math'}


class SchoolMathGrade(BaseModel):
    model_config = ConfigDict(extra='forbid')
    grade: int = Field(strict=True, ge=1, le=9)
    gradeScale: Literal[5, 9]
    examDate: date | None = None

    @field_validator('gradeScale', mode='before')
    @classmethod
    def integer_scale(cls, value):
        if type(value) is not int:
            raise ValueError('grade scale must be an integer')
        return value

    @field_validator('examDate', mode='before')
    @classmethod
    def iso_date(cls, value):
        if value is not None and not isinstance(value, str) and type(value) is not date:
            raise ValueError('exam date must be an ISO date')
        return value

    @model_validator(mode='after')
    def grade_fits_scale(self):
        if self.grade > self.gradeScale:
            raise ValueError('grade exceeds its scale')
        return self


class NationalMathGrade(SchoolMathGrade):
    gradeScale: Literal[9]


class MathGradesPatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    SCHOOL: SchoolMathGrade | None = Field(default=None, description='내신 성적. null은 내신만 삭제, 생략은 유지.')
    MOCK: NationalMathGrade | None = Field(default=None, description='모의고사 성적. null은 모의고사만 삭제, 생략은 유지.')
    CSAT: NationalMathGrade | None = Field(default=None, description='수능 성적. null은 수능만 삭제, 생략은 유지.')


def public_math_grades(user):
    result = {}
    for exam, prefix in EXAM_PREFIXES.items():
        grade = user[prefix + '_grade']
        result[exam] = (None if grade is None else
                        {'grade': grade, 'gradeScale': user[prefix + '_grade_scale'],
                         'examDate': user[prefix + '_exam_date']})
    return result


def save_math_grades(c, user_id, body):
    with c.transaction():
        return _save_math_grades(c, user_id, body)


def _save_math_grades(c, user_id, body):
    # Serialize both old and new callers; a partial update must preserve other exam types.
    user = c.execute('SELECT * FROM public.users WHERE id=%s FOR UPDATE', (user_id,)).fetchone()
    if user is None:
        return None
    if 'mathGrades' in body.model_fields_set:
        changes = {exam: getattr(body.mathGrades, exam) for exam in EXAM_PREFIXES
                   if exam in body.mathGrades.model_fields_set}
    elif body.mathGrade is not None:
        changes = {body.mathExamType: SchoolMathGrade(
            grade=body.mathGrade, gradeScale=body.mathGradeScale, examDate=body.mathExamDate)}
    elif user['math_exam_type'] is not None:
        changes = {user['math_exam_type']: None}
    else:
        changes = {}
    if not changes:
        return user

    updates = {}
    projected_exam = user['math_exam_type']
    for exam, value in changes.items():
        prefix = EXAM_PREFIXES[exam]
        updates[prefix + '_grade'] = value.grade if value else None
        updates[prefix + '_grade_scale'] = value.gradeScale if value else None
        updates[prefix + '_exam_date'] = value.examDate if value else None
        if value is not None:
            projected_exam = exam
    user.update(updates)
    if projected_exam is None or user[EXAM_PREFIXES[projected_exam] + '_grade'] is None:
        projected_exam = next((exam for exam, prefix in EXAM_PREFIXES.items()
                               if user[prefix + '_grade'] is not None), None)
    prefix = EXAM_PREFIXES.get(projected_exam)
    updates.update(math_grade=user[prefix + '_grade'] if prefix else None,
                   math_grade_scale=user[prefix + '_grade_scale'] if prefix else None,
                   math_exam_type=projected_exam,
                   math_exam_date=user[prefix + '_exam_date'] if prefix else None)
    # Column names come exclusively from the fixed mapping above, never request keys.
    assignments = ','.join(name + '=%s' for name in updates)
    row = c.execute('UPDATE public.users SET ' + assignments + ' WHERE id=%s RETURNING *',
                    (*updates.values(), user_id)).fetchone()
    from learner_model import sync_profile
    sync_profile(c, user_id)
    return row
