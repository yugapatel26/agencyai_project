"""Count the checker's verdicts across the six runs. This is the project's main evidence.

Usage (from the repository root):
    python scripts/count_verdicts.py

Reads data/<run>/summary.md (all 240 experiments) and data/<run>/validation/<exp>/validation.json
(the 219 that reached the checker). It also confirms that each report agrees with summary.md and
was written by the checker in automation/validate_run.py (the report stores that file's sha256).
If hand_check/hand_check.csv has answers, it also prints how often you agreed with the checker.
Exits with status 1 if any consistency check fails.
"""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
RUNS = [  # (folder under data/, model tested, round)
    ('per_video_round_02', 'Qwen3-VL-4B', 1),
    ('round2', 'Qwen3-VL-4B', 2),
    ('internvl_round1', 'InternVL3.5-8B', 1),
    ('internvl_round2', 'InternVL3.5-8B', 2),
    ('minicpm_round1', 'MiniCPM-V-4.5', 1),
    ('minicpm_round2', 'MiniCPM-V-4.5', 2),
]
VERDICTS = ['VALID', 'INVALID', 'NEEDS_REVIEW', 'SIMULATION_FAILED', 'TRANSLATION_FAILED']
REACHED_CHECKER = {'VALID', 'INVALID', 'NEEDS_REVIEW'}  # the others never produced a clip


def summary_verdicts(run):
    """{experiment id: verdict}, read from the table in data/<run>/summary.md."""
    verdicts = {}
    for line in (DATA / run / 'summary.md').read_text(encoding='utf-8').splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if len(cells) >= 2 and cells[0].startswith('v'):
            verdicts[cells[0]] = cells[1]
    return verdicts


def is_start_only(check):
    """True if a FAIL check is about the obstacle's position in the clip's first 0.5 s only."""
    if check['check'] == 'actor_ahead_same_lane':  # only ever looks at frame 0
        return True
    if check['check'] == 'remains_ahead':
        # The report keeps up to 10 violations; 0.0-0.5 s is only 6 frames at 10 FPS,
        # so a list ending by 0.5 s was not cut short.
        times = [v[0] for v in check['evidence'].get('violations', [])]
        return bool(times) and max(times) <= 0.5
    return False


def rejection_reasons():
    """Sort the INVALID clips by why the checker rejected them."""
    only_blocked = only_start = other = 0
    for run, _, _ in RUNS:
        for path in sorted((DATA / run / 'validation').glob('*/validation.json')):
            report = json.loads(path.read_text(encoding='utf-8'))
            if report['verdict'] != 'INVALID':
                continue
            statuses = {r['status'] for r in report['requirements']}
            fails = [c for c in report['checks'] if c['status'] == 'FAIL']
            if 'FAIL' not in statuses:
                only_blocked += 1
            elif 'BLOCKED' not in statuses and all(is_start_only(c) for c in fails):
                only_start += 1
            else:
                other += 1
    total = only_blocked + only_start + other
    print('\nWhy the checker rejected the %d INVALID clips:' % total)
    print('  %2d only BLOCKED: the spec asks for something the simulator cannot do or the checker cannot check'
          % only_blocked)
    print('  %2d only the obstacle-position rule in the first 0.5 s of the clip' % only_start)
    print('  %2d other failed checks' % other)


def hand_check_agreement():
    sheet = ROOT / 'hand_check' / 'hand_check.csv'
    key = ROOT / 'hand_check' / 'answer_key.json'
    if not (sheet.exists() and key.exists()):
        return
    answers = json.loads(key.read_text(encoding='utf-8'))
    with sheet.open(newline='', encoding='utf-8') as f:
        rows = [r for r in csv.DictReader(f) if r['matches_spec'].strip().lower() in ('yes', 'no')]
    if not rows:
        print('\nHand check: no answers filled in yet.')
        return
    agreed = Counter()
    checked = Counter()
    disagreements = []
    for r in rows:
        checker = answers[r['clip']]['checker_verdict']
        you_say_match = r['matches_spec'].strip().lower() == 'yes'
        checked[checker] += 1
        if you_say_match == (checker == 'VALID'):
            agreed[checker] += 1
        else:
            disagreements.append('  %s (%s/%s): checker %s, you said %s. %s' % (
                r['clip'], answers[r['clip']]['run'], answers[r['clip']]['experiment'], checker,
                r['matches_spec'].strip(), r.get('note', '').strip()))
    print('\nHand check: you agreed with the checker on %d of %d clips.' % (sum(agreed.values()), len(rows)))
    for verdict in sorted(checked):
        print('  checker said %s: you agreed on %d of %d' % (verdict, agreed[verdict], checked[verdict]))
    if disagreements:
        print('Disagreements:')
        print('\n'.join(disagreements))


def main():
    checker_sha = hashlib.sha256((ROOT / 'automation' / 'validate_run.py').read_bytes()).hexdigest()
    totals = Counter()
    n_experiments = 0
    n_reports = 0
    problems = []

    print('| Model | Round | Experiments | ' + ' | '.join(VERDICTS) + ' |')
    print('|---' * (3 + len(VERDICTS)) + '|')
    for run, model, rnd in RUNS:
        verdicts = summary_verdicts(run)
        counts = Counter(verdicts.values())
        totals.update(counts)
        n_experiments += len(verdicts)
        print('| %s | %d | %d | %s |' % (model, rnd, len(verdicts), ' | '.join(str(counts[v]) for v in VERDICTS)))

        for exp, verdict in sorted(verdicts.items()):
            if verdict not in VERDICTS:
                problems.append('%s/%s: unknown verdict %r in summary.md' % (run, exp, verdict))
            report_path = DATA / run / 'validation' / exp / 'validation.json'
            if not report_path.exists():
                if verdict in REACHED_CHECKER:
                    problems.append('%s/%s: %s in summary.md but no checker report' % (run, exp, verdict))
                continue
            report = json.loads(report_path.read_text(encoding='utf-8'))
            n_reports += 1
            if report['verdict'] != verdict:
                problems.append('%s/%s: report says %s, summary.md says %s' % (run, exp, report['verdict'], verdict))
            if report.get('validator_sha256') != checker_sha:
                problems.append('%s/%s: report was written by a different version of the checker' % (run, exp))
    print('| **All** | | %d | %s |' % (n_experiments, ' | '.join(str(totals[v]) for v in VERDICTS)))

    valid = totals['VALID']
    print('\n%d of %d experiments (%.0f%%) produced a clip that passed the checker. The other %d (%.0f%%) '
          'were stopped before any model saw them.' % (valid, n_experiments, 100.0 * valid / n_experiments,
                                                      n_experiments - valid, 100.0 * (n_experiments - valid) / n_experiments))
    if problems:
        print('\nConsistency problems:')
        print('\n'.join('  ' + p for p in problems))
    else:
        print('All %d checker reports agree with summary.md and were written by automation/validate_run.py '
              '(sha256 %s...).' % (n_reports, checker_sha[:12]))

    rejection_reasons()
    hand_check_agreement()
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
