"""Versioned review-selection heuristic only. Never feeds EXP/Rating."""
import math


def _probability(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and 0 <= number <= 1 else None


def validate_parameters(parameters):
    weight = _probability(parameters.get('lambda'))
    easy = _probability(parameters.get('easyMinimum'))
    medium = _probability(parameters.get('mediumMinimum'))
    if weight is None or easy is None or medium is None or not medium < easy:
        raise ValueError('INVALID_DIFFICULTY_POLICY')
    return weight, easy, medium


def difficulty_snapshot(row, policy):
    parameters = policy['parameters']
    weight, easy, medium = validate_parameters(parameters)
    p = _probability(row.get('source_correct_rate'))
    warnings = ['SOURCE_POPULATION_NOT_CALIBRATED']
    if row.get('correct_rate_trust', 'UNKNOWN') != 'REVIEWED':
        warnings.append('SOURCE_RELIABILITY_UNVERIFIED')
    result = {'policyId': policy['id'], 'parameters': parameters, 'difficulty': 'UNKNOWN',
              'method': 'UNAVAILABLE', 'originalCorrectRate': p, 'chanceCorrectedRate': None,
              'effectiveCorrectRate': None, 'choiceCount': None, 'warnings': warnings,
              'source': row.get('correct_rate_source'), 'sourceUrl': row.get('correct_rate_source_url'),
              'exam': row.get('source_metadata', {}), 'aiEstimateUsed': False,
              'purpose': 'TEMPORARY_REVIEW_HEURISTIC_NOT_IRT'}
    if row.get('manual_difficulty') and parameters.get('manualPriority', True):
        if row['manual_difficulty'] not in ('EASY', 'MEDIUM', 'HARD') or not row.get('difficulty_reviewed_by'):
            raise ValueError('INVALID_REVIEWED_DIFFICULTY')
        result.update(difficulty=row['manual_difficulty'], method='ADMIN_REVIEWED',
                      reviewedBy=row['difficulty_reviewed_by'], reason=row.get('difficulty_reason'))
        return result
    if p is None:
        result['warnings'].append('CORRECT_RATE_MISSING' if row.get('source_correct_rate') is None else 'CORRECT_RATE_INVALID')
        return result
    if not row.get('correct_rate_source') or not row.get('correct_rate_source_url'):
        result['warnings'].append('CORRECT_RATE_PROVENANCE_MISSING')
        return result
    if row['format'] == 'CHOICE':
        choices = row.get('choices')
        if (not isinstance(choices, list) or len(choices) < 2 or
                any(not isinstance(ch, dict) or not str(ch.get('id', '')).strip() or not str(ch.get('text', '')).strip() for ch in choices) or
                len({str(ch['id']) for ch in choices}) != len(choices)):
            result['warnings'].append('VALID_CHOICE_COUNT_UNAVAILABLE')
            return result
        k = len(choices)
        chance = 1 / k
        corrected = min(1.0, max(0.0, (p - chance) / (1 - chance)))
        effective = (1 - weight) * p + weight * corrected
        result.update(chanceCorrectedRate=corrected, choiceCount=k, method='CHANCE_SHRINKAGE_HEURISTIC')
        if p <= chance:
            result['warnings'].append('AT_OR_BELOW_CHANCE')
    elif row['format'] == 'INTEGER':
        effective = p
        result['method'] = 'OBSERVED_NO_CHANCE_CORRECTION'
    else:
        result['warnings'].append('UNSUPPORTED_FORMAT')
        return result
    result['effectiveCorrectRate'] = effective
    result['difficulty'] = 'EASY' if effective >= easy else 'MEDIUM' if effective >= medium else 'HARD'
    return result
