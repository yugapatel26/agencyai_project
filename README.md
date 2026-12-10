# Validation gate for AI-designed driving experiments

An AI (Astra) designs short CARLA driving scenes to test how well vision-language models describe
driving video. The simulator does not always produce the scene that was asked for. This repository
holds the checker that compares each simulated clip against its spec before any model sees it, plus
the saved checker results for 240 experiments (3 models x 2 rounds).

## Setup

1. Python 3.10 or newer (tested with 3.13.11).
2. `pip install -r requirements.txt` (tested with numpy 2.5.4 and opencv 5.0.0).
3. Run the tests from the repository root:

   ```bash
   python -m unittest tests/test_offline.py -v
   ```

   Expected: `Ran 32 tests ... OK`. No simulator, GPU, or API key is needed.

## Reproduce the main numbers

```bash
python scripts/count_verdicts.py
```

Expected: a table per model and round, then `144 of 240 experiments (60%) produced a clip that
passed the checker` and `All 219 checker reports agree with summary.md and were written by
automation/validate_run.py`. Once the hand check is filled in, it also prints how often the
person checking agreed with the checker.

## Hand check

The hand check tests the checker itself on a random sample of 10 clips it passed and 10 it rejected.
It needs the videos, so it runs only where the original UROP repository is available:

```bash
python scripts/pick_hand_check.py --source ~/generative_simulator
```

Then, for each `hand_check/clips/clip_XX/`, watch `video.mp4`, read `requirements.txt`, and fill in
`hand_check/hand_check.csv` (`matches_spec` = yes or no, plus a note). Judge from the video, not from
the text printed on the contact sheet frames. Don't open `hand_check/answer_key.json` until you
finish. Then run `python scripts/count_verdicts.py` again.

## Contents

| Path | What it is |
|---|---|
| `automation/validate_run.py` | The checker. It turns one simulated clip into a PASS / FAIL / NEEDS_REVIEW / BLOCKED verdict per requirement. |
| `automation/sim_checks.py` | Shared checks used by the checker (timeline rules, turn direction, stop distance). |
| `automation/spec_compiler.py` | Turns Astra's plan into typed specs with requirement IDs. |
| `automation/motion_profile.py` | Planned ego motion over time (used by the tests). |
| `tests/test_offline.py` | Offline tests for the files above. |
| `generated_experiments/` | The first three experiments' plan and specs (inputs for the tests). |
| `data/<run>/summary.md` | One table per run: checker verdict and judge grade for each experiment. |
| `data/<run>/validation/<exp>/validation.json` | The checker's full report for one clip: each requirement's text, its verdict, and the checks behind it. |
| `scripts/count_verdicts.py` | Counts the verdicts, checks the reports against `summary.md` and the checker version, and scores the hand check. |
| `scripts/pick_hand_check.py` | Picks the random sample for the hand check and copies its clips in. |
| `hand_check/` | Created by `pick_hand_check.py`: the sampled clips, the answer sheet, and the answer key. Videos stay local. |

The six runs are `per_video_round_02` and `round2` (Qwen3-VL-4B), `internvl_round1` and
`internvl_round2` (InternVL3.5-8B), and `minicpm_round1` and `minicpm_round2` (MiniCPM-V-4.5).

219 of the 240 experiments have a checker report. The other 21 failed before the checker ran
(18 simulation failures, 3 translation failures); `summary.md` lists them.

Not included: the videos, the contact sheets and key frames (except the hand-check sample), the
simulator's event logs, the simulator and planning code, and API keys.

## Where this came from

`automation/`, `generated_experiments/` and `data/` were copied unchanged on 2026-12-09 from a UROP
research repository. `tests/test_offline.py` keeps only lines 1-331 of the original (the tests for
the files above). Every checker report records the sha256 of the checker that wrote it, and all 219
match `automation/validate_run.py` here. `scripts/` was written with Claude Code on 2026-12-09.

<!-- TODO(author): state who wrote validate_run.py, sim_checks.py and motion_profile.py (last edited
2026-11-09), and spec_compiler.py and the tests (last edited 2026-11-17 during a Claude Code session). -->
