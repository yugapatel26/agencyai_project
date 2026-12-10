# Run round2

| Experiment | Simulation verdict | Non-passing requirements | Qwen | Judge accuracy |
|---|---|---|---|---|
| v01_e1_f1 | VALID | - | ok | Partially Correct |
| v01_e1_f2 | INVALID | V01E1F2-J1:FAIL | - | - |
| v01_e1_f3 | VALID | - | ok | Partially Correct |
| v01_e2_f2 | VALID | - | ok | Partially Correct |
| v01_e2_f3 | VALID | - | ok | Partially Correct |
| v01_e2_f5 | SIMULATION_FAILED | - | - | - |
| v02_e1_f1 | SIMULATION_FAILED | - | - | - |
| v02_e1_f2 | VALID | - | ok | Partially Correct |
| v02_e1_f3 | VALID | - | ok | Partially Correct |
| v02_e2_f2 | VALID | - | ok | Partially Correct |
| v02_e2_f3 | INVALID | V02E2F3-N1:FAIL, V02E2F3-U1:BLOCKED, V02E2F3-U2:BLOCKED | - | - |
| v02_e2_f4 | INVALID | V02E2F4-A2:FAIL, V02E2F4-A3:FAIL | - | - |
| v04_e2_f2 | VALID | - | ok | Partially Correct |
| v04_e2_f4 | INVALID | V04E2F4-U1:BLOCKED | - | - |
| v04_e2_f5 | INVALID | V04E2F5-U1:BLOCKED, V04E2F5-U2:BLOCKED | - | - |
| v04_e3_f1 | VALID | - | ok | Partially Correct |
| v04_e3_f4 | INVALID | V04E3F4-A2:FAIL, V04E3F4-A3:FAIL | - | - |
| v04_e3_f5 | VALID | - | ok | Partially Correct |
| v05_e1_f2 | NEEDS_REVIEW | V05E1F2-G2:NEEDS_REVIEW | - | - |
| v05_e1_f3 | VALID | - | ok | Partially Correct |
| v05_e1_f5 | VALID | - | ok | Partially Correct |
| v05_e3_f2 | VALID | - | ok | Partially Correct |
| v05_e3_f3 | VALID | - | ok | Partially Correct |
| v05_e3_f5 | NEEDS_REVIEW | V05E3F5-S2:NEEDS_REVIEW | - | - |
| v06_e1_f1 | VALID | - | ok | Partially Correct |
| v06_e1_f2 | VALID | - | ok | Partially Correct |
| v06_e1_f3 | VALID | - | ok | Partially Correct |
| v06_e2_f1 | VALID | - | ok | Partially Correct |
| v06_e2_f2 | INVALID | V06E2F2-A3:FAIL | - | - |
| v06_e2_f5 | VALID | - | ok | Partially Correct |
| v06_e3_f1 | VALID | - | ok | Partially Correct |
| v06_e3_f2 | VALID | - | ok | Incorrect |
| v06_e3_f4 | SIMULATION_FAILED | - | - | - |
| v07_e1_f2 | VALID | - | ok | Partially Correct |
| v07_e1_f3 | SIMULATION_FAILED | - | - | - |
| v07_e1_f4 | NEEDS_REVIEW | V07E1F4-S2:NEEDS_REVIEW | - | - |
| v07_e2_f2 | VALID | - | ok | Partially Correct |
| v07_e2_f3 | VALID | - | ok | Partially Correct |
| v07_e2_f4 | VALID | - | ok | Partially Correct |
| v08_e1_f3 | VALID | - | ok | Partially Correct |
| v08_e1_f4 | VALID | - | ok | Incorrect |
| v08_e1_f5 | NEEDS_REVIEW | V08E1F5-S2:NEEDS_REVIEW | - | - |
| v08_e2_f2 | SIMULATION_FAILED | - | - | - |
| v08_e2_f3 | VALID | - | ok | Partially Correct |
| v08_e2_f5 | INVALID | V08E2F5-N1:FAIL, V08E2F5-U1:BLOCKED | - | - |
| v08_e3_f3 | VALID | - | ok | Partially Correct |
| v08_e3_f4 | INVALID | V08E3F4-A2:FAIL, V08E3F4-A3:FAIL | - | - |
| v08_e3_f5 | VALID | - | ok | Partially Correct |
| v09_e2_f1 | INVALID | V09E2F1-A1:FAIL | - | - |
| v09_e2_f2 | VALID | - | ok | Partially Correct |
| v09_e2_f5 | NEEDS_REVIEW | V09E2F5-R2:NEEDS_REVIEW | - | - |
| v09_e3_f1 | TRANSLATION_FAILED | - | - | - |
| v09_e3_f2 | INVALID | V09E3F2-A3:FAIL | - | - |
| v09_e3_f4 | VALID | - | ok | Partially Correct |
| v10_e1_f1 | VALID | - | ok | Partially Correct |
| v10_e1_f2 | VALID | - | ok | Partially Correct |
| v10_e1_f5 | VALID | - | ok | Partially Correct |
| v10_e2_f1 | VALID | - | ok | Incorrect |
| v10_e2_f3 | VALID | - | ok | Partially Correct |
| v10_e2_f4 | INVALID | V10E2F4-A1:FAIL | - | - |
| v10_e3_f2 | VALID | - | ok | Partially Correct |
| v10_e3_f3 | VALID | - | ok | Partially Correct |
| v10_e3_f4 | VALID | - | ok | Partially Correct |

Quarantined (not sent to Qwen/judge): v01_e1_f2, v01_e2_f5, v02_e1_f1, v02_e2_f3, v02_e2_f4, v04_e2_f4, v04_e2_f5, v04_e3_f4, v05_e1_f2, v05_e3_f5, v06_e2_f2, v06_e3_f4, v07_e1_f3, v07_e1_f4, v08_e1_f5, v08_e2_f2, v08_e2_f5, v08_e3_f4, v09_e2_f1, v09_e2_f5, v09_e3_f1, v09_e3_f2, v10_e2_f4

**v02_e2_f3 blockers:**
- Simulator cannot implement or verify this requirement

**v04_e2_f4 blockers:**
- Simulator cannot implement or verify this requirement

**v04_e2_f5 blockers:**
- Simulator cannot implement or verify this requirement

**v08_e2_f5 blockers:**
- Simulator cannot implement or verify this requirement

**v09_e3_f1 blockers:**
- Astra's proposal could not be turned into a valid simulator timeline
