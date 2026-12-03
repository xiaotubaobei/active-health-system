"""Compare real GPU assessment counts with RepCount CSV annotations.

Count agreement does not validate angle accuracy, visual descriptions or grading.
Writes each complete assessment separately so frame observations can be reviewed.
"""
import argparse
import csv
import json
from pathlib import Path
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--annotations', type=Path, required=True)
    parser.add_argument('--videos', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--endpoint', default='http://127.0.0.1:18177/evaluate')
    parser.add_argument('--names', nargs='+', help='Optional video filenames to include')
    parser.add_argument('--verified-names', nargs='*', default=[],
                        help='Only names whose original media identity and annotations were independently verified enter error metrics')
    args = parser.parse_args()
    with args.annotations.open(encoding='utf-8-sig', newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r.get('type') == 'squat'
                and (not args.names or r['name'] in args.names)]
    # Local demos have a repcount_ prefix; no conversion or trimming is performed here.
    cases = [(r, args.videos / ('repcount_' + Path(r['name']).name)) for r in rows]
    cases = [(r, p) for r, p in cases if p.is_file()]
    if not cases:
        raise SystemExit('No annotated squat videos found in the supplied directory')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    reports = args.output.parent / (args.output.stem + '-reports')
    reports.mkdir(parents=True, exist_ok=True)
    results = []
    def save():
        available = [r for r in results if r.get('absolute_error') is not None]
        data = {'scope': 'Media/annotation identity must be independently verified; legacy demo filenames can be mismatched. Metrics cover verified names only; not visual text or grading accuracy.',
                'endpoint': args.endpoint, 'samples': len(results), 'verified_comparisons': len(available),
                'exact_matches': sum(r.get('absolute_error') == 0 for r in available),
                'mean_absolute_error_available': sum(r['absolute_error'] for r in available) / len(available) if available else None,
                'results': results}
        args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    for row, path in cases:
        verified = row['name'] in args.verified_names
        record = {'video': path.name, 'annotation_count': int(row['count']), 'media_annotation_verified': verified}
        started = time.monotonic()
        request = urllib.request.Request(args.endpoint, data=json.dumps({
            'video_path': str(path.resolve()), 'exercise_name': '深蹲',
            'pose_summary': {'motion_analysis': {'rep_count': 99999}}}).encode(),
            headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                result = json.load(response)
            (reports / (path.stem + '.json')).write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding='utf-8')
            motion = result.get('motion_analysis', {})
            count = motion.get('rep_count')
            if type(count) is not int or count < 0:
                count = None
            record.update(predicted_count=count,
                          absolute_error=abs(count - record['annotation_count']) if count is not None and verified else None,
                          valid_ratio=motion.get('valid_ratio'), status=result.get('status'),
                          postprocessing_version=result.get('postprocessing', {}).get('version'),
                          summary=result.get('summary'), advice=result.get('advice'),
                          observations=result.get('observations', []), score=result.get('score'))
        except (urllib.error.URLError, ValueError, OSError) as exc:
            record['error'] = str(exc)
        record['elapsed_sec'] = round(time.monotonic() - started, 2)
        results.append(record)
        save()
        print(json.dumps(record, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
