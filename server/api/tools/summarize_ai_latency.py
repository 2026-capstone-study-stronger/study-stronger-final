"""Summarize only ai_timing records from a worker/journal log; no dependencies."""
import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path


def summarize(lines):
    groups = defaultdict(list)
    for line in lines:
        start = line.find('{"event":"ai_timing"')
        if start < 0:
            continue
        try:
            record = json.loads(line[start:])
        except ValueError:
            continue
        seconds = record.get('seconds')
        if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or not math.isfinite(seconds) or seconds < 0:
            continue
        key = (record.get('stage'), record.get('callKind'))
        groups[key].append(record)
    rows = []
    for (stage, kind), records in sorted(groups.items(), key=lambda pair: str(pair[0])):
        times = sorted(record['seconds'] for record in records)
        rows.append({'stage': stage, 'callKind': kind, 'count': len(times),
                     'errors': sum(record.get('status') == 'error' for record in records),
                     'p50Seconds': round(statistics.median(times), 4),
                     'p95Seconds': round(times[math.ceil(len(times) * 0.95) - 1], 4),
                     'maxSeconds': round(times[-1], 4),
                     'totalInputTokens': sum(record.get('input_tokens', 0)+record.get('cache_read_input_tokens', 0)
                                             +record.get('cache_creation_input_tokens', 0) for record in records),
                     'uncachedInputTokens': sum(record.get('input_tokens', 0) for record in records),
                     'outputTokens': sum(record.get('output_tokens', 0) for record in records),
                     'cacheReadTokens': sum(record.get('cache_read_input_tokens', 0) for record in records),
                     'cacheCreationTokens': sum(record.get('cache_creation_input_tokens', 0) for record in records),
                     'extraValidationAttempts': sum(max(0, record.get('tries', 1) - 1) for record in records)})
    return {'groups': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log', nargs='?', type=Path, help='Read stdin when omitted')
    args = parser.parse_args()
    if args.log:
        with args.log.open(encoding='utf-8', errors='replace') as stream:
            result = summarize(stream)
    else:
        result = summarize(sys.stdin)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
