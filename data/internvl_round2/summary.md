# Run internvl_round2

| Experiment | Simulation verdict | Non-passing requirements | InternVL | Judge accuracy |
|---|---|---|---|---|
| v01_e2_f2 | VALID | - | ok | Partially Correct |
| v01_e2_f3 | SIMULATION_FAILED | - | - | - |
| v01_e2_f5 | INVALID | V01E2F5-U1:BLOCKED | - | - |
| v02_e1_f2 | VALID | - | ok | Partially Correct |
| v02_e1_f3 | VALID | - | ok | Partially Correct |
| v02_e1_f4 | INVALID | V02E1F4-A2:FAIL, V02E1F4-A3:FAIL | - | - |
| v03_e1_f1 | INVALID | V03E1F1-U1:BLOCKED | - | - |
| v03_e1_f2 | VALID | - | ok | Partially Correct |
| v03_e1_f5 | SIMULATION_FAILED | - | - | - |
| v03_e3_f2 | VALID | - | ok | Partially Correct |
| v03_e3_f3 | VALID | - | ok | Partially Correct |
| v03_e3_f5 | VALID | - | ok | Partially Correct |
| v04_e1_f1 | VALID | - | ok | Partially Correct |
| v04_e1_f2 | VALID | - | ok | Incorrect |
| v04_e1_f5 | NEEDS_REVIEW | V04E1F5-S2:NEEDS_REVIEW | - | - |
| v05_e1_f2 | NEEDS_REVIEW | V05E1F2-G2:NEEDS_REVIEW | - | - |
| v05_e1_f3 | VALID | - | ok | Partially Correct |
| v05_e1_f4 | VALID | - | ok | Partially Correct |
| v06_e1_f1 | VALID | - | ok | Partially Correct |
| v06_e1_f3 | NEEDS_REVIEW | V06E1F3-G2:NEEDS_REVIEW | - | - |
| v06_e1_f4 | VALID | - | ok | Partially Correct |
| v06_e2_f2 | INVALID | V06E2F2-A3:FAIL | - | - |
| v06_e2_f4 | INVALID | V06E2F4-A3:FAIL | - | - |
| v06_e2_f5 | VALID | - | ok | Partially Correct |
| v07_e1_f2 | VALID | - | ok | Partially Correct |
| v07_e1_f3 | VALID | - | ok | Partially Correct |
| v07_e1_f4 | NEEDS_REVIEW | V07E1F4-S2:NEEDS_REVIEW | - | - |
| v07_e2_f2 | INVALID | V07E2F2-A3:FAIL | - | - |
| v07_e2_f4 | VALID | - | ok | Partially Correct |
| v07_e2_f5 | TRANSLATION_FAILED | - | - | - |
| v08_e1_f1 | TRANSLATION_FAILED | - | - | - |
| v08_e1_f2 | VALID | - | ok | Partially Correct |
| v08_e1_f3 | VALID | - | ok | Partially Correct |
| v08_e2_f2 | VALID | - | ok | Partially Correct |
| v08_e2_f3 | VALID | - | ok | Partially Correct |
| v08_e2_f4 | INVALID | V08E2F4-A1:FAIL, V08E2F4-A3:FAIL | - | - |
| v09_e3_f1 | VALID | - | ok | Partially Correct |
| v09_e3_f2 | INVALID | V09E3F2-A3:FAIL | - | - |
| v09_e3_f3 | INVALID | V09E3F3-A3:FAIL | - | - |

Quarantined (not sent to InternVL/judge): v01_e2_f3, v01_e2_f5, v02_e1_f4, v03_e1_f1, v03_e1_f5, v04_e1_f5, v05_e1_f2, v06_e1_f3, v06_e2_f2, v06_e2_f4, v07_e1_f4, v07_e2_f2, v07_e2_f5, v08_e1_f1, v08_e2_f4, v09_e3_f2, v09_e3_f3

**v01_e2_f5 blockers:**
- Simulator cannot implement or verify this requirement

**v03_e1_f1 blockers:**
- Simulator cannot implement or verify this requirement

**v07_e2_f5 blockers:**
- Astra's proposal could not be turned into a valid simulator timeline

**v08_e1_f1 blockers:**
- Astra's proposal could not be turned into a valid simulator timeline
