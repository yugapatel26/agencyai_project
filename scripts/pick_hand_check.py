"""Set up a blind hand check of the checker on a random sample of clips.

Usage (from the repository root):
    python scripts/pick_hand_check.py --source ~/generative_simulator [--per-verdict 10] [--seed 0]

Picks --per-verdict clips the checker passed (VALID) and as many it rejected (INVALID), at random,
from the six runs. NEEDS_REVIEW clips are left out because the checker made no call on them.
Each clip is copied from the original UROP repository (--source) into hand_check/clips/clip_XX/:
    video.mp4          the simulated clip (kept local; *.mp4 is in .gitignore)
    contact_sheet.png  key frames from the clip
    requirements.txt   what the clip was supposed to show, without the checker's verdicts
Clip numbers are shuffled, so their order does not give the verdict away.

Also writes:
    hand_check/hand_check.csv   one row per clip; fill in matches_spec (yes/no) and a note
    hand_check/answer_key.json  the checker's verdicts; do not open it until you have finished
Refuses to run if hand_check/ already exists.
"""
import argparse
import csv
import json
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
OUT = ROOT / 'hand_check'
RUNS = ['per_video_round_02', 'round2', 'internvl_round1', 'internvl_round2', 'minicpm_round1', 'minicpm_round2']


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--source', required=True, type=Path, help='the original repository (has runs/<run>/sim/...)')
    ap.add_argument('--per-verdict', type=int, default=10)
    ap.add_argument('--seed', type=int, default=0)
    args = ap.parse_args()
    source = args.source.expanduser().resolve()

    if OUT.exists():
        sys.exit('%s already exists. Move or delete it first.' % OUT)

    pool = {'VALID': [], 'INVALID': []}
    for run in RUNS:
        for report_path in sorted((DATA / run / 'validation').glob('*/validation.json')):
            report = json.loads(report_path.read_text(encoding='utf-8'))
            if report['verdict'] in pool:
                pool[report['verdict']].append((run, report_path.parent.name, report))

    rng = random.Random(args.seed)
    picked = []
    for verdict in sorted(pool):
        if len(pool[verdict]) < args.per_verdict:
            sys.exit('Only %d %s clips available.' % (len(pool[verdict]), verdict))
        picked += rng.sample(pool[verdict], args.per_verdict)
    rng.shuffle(picked)

    answer_key = {}
    for i, (run, exp, report) in enumerate(picked, 1):
        clip = 'clip_%02d' % i
        sim_dir = source / 'runs' / run / Path(*Path(report['sim_dir']).parts[-3:])  # sim/<exp>/attempt_N
        video = sim_dir / 'video.mp4'
        sheet = source / 'runs' / run / 'validation' / exp / 'contact_sheet.png'
        for path in (video, sheet):
            if not path.exists():
                sys.exit('Missing %s' % path)

        clip_dir = OUT / 'clips' / clip
        clip_dir.mkdir(parents=True)
        shutil.copy2(video, clip_dir / 'video.mp4')
        shutil.copy2(sheet, clip_dir / 'contact_sheet.png')
        lines = ['%s: %s' % (r['requirement_id'], r['text']) for r in report['requirements']]
        (clip_dir / 'requirements.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')

        answer_key[clip] = {
            'run': run,
            'experiment': exp,
            'checker_verdict': report['verdict'],
            'non_passing': ['%s:%s' % (r['requirement_id'], r['status'])
                            for r in report['requirements'] if r['status'] != 'PASS'],
        }

    with (OUT / 'hand_check.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['clip', 'matches_spec', 'note'])
        for clip in sorted(answer_key):
            writer.writerow([clip, '', ''])
    (OUT / 'answer_key.json').write_text(json.dumps(answer_key, indent=2) + '\n', encoding='utf-8')

    print('Wrote %d clips to %s (seed %d).' % (len(answer_key), OUT, args.seed))
    print('For each clip, watch video.mp4 and read requirements.txt, then fill in hand_check.csv:')
    print('  matches_spec = yes if the clip shows every requirement, no if any is wrong.')
    print('Judge from what you see, not from the text printed on the contact sheet frames.')
    print('Then run: python scripts/count_verdicts.py')


if __name__ == '__main__':
    main()
