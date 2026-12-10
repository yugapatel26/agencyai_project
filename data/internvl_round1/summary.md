# Run internvl_round1

| Experiment | Simulation verdict | Non-passing requirements | InternVL | Judge accuracy |
|---|---|---|---|---|
| v01_e1 | SIMULATION_FAILED | - | - | - |
| v01_e2 | VALID | - | ok | Partially Correct |
| v01_e3 | INVALID | V01E3-S1:FAIL, V01E3-S2:FAIL | - | - |
| v02_e1 | VALID | - | ok | Partially Correct |
| v02_e2 | NEEDS_REVIEW | V02E2-S2:NEEDS_REVIEW | - | - |
| v02_e3 | INVALID | V02E3-A2:FAIL | - | - |
| v03_e1 | VALID | - | ok | Partially Correct |
| v03_e2 | NEEDS_REVIEW | V03E2-S2:NEEDS_REVIEW | - | - |
| v03_e3 | VALID | - | ok | Partially Correct |
| v04_e1 | VALID | - | ok | Partially Correct |
| v04_e2 | INVALID | V04E2-S2:FAIL, V04E2-U1:BLOCKED | - | - |
| v04_e3 | INVALID | V04E3-A2:FAIL, V04E3-A3:FAIL | - | - |
| v05_e1 | VALID | - | ok | Partially Correct |
| v05_e2 | INVALID | V05E2-S2:NEEDS_REVIEW, V05E2-U1:BLOCKED | - | - |
| v05_e3 | INVALID | V05E3-U1:BLOCKED, V05E3-U2:BLOCKED, V05E3-U3:BLOCKED, V05E3-U4:BLOCKED | - | - |
| v06_e1 | VALID | - | ok | Partially Correct |
| v06_e2 | VALID | - | ok | Partially Correct |
| v06_e3 | NEEDS_REVIEW | V06E3-S2:NEEDS_REVIEW | - | - |
| v07_e1 | VALID | - | ok | Partially Correct |
| v07_e2 | VALID | - | ok | Partially Correct |
| v07_e3 | NEEDS_REVIEW | V07E3-S2:NEEDS_REVIEW | - | - |
| v08_e1 | VALID | - | ok | Partially Correct |
| v08_e2 | VALID | - | ok | Partially Correct |
| v08_e3 | SIMULATION_FAILED | - | - | - |
| v09_e1 | SIMULATION_FAILED | - | - | - |
| v09_e2 | SIMULATION_FAILED | - | - | - |
| v09_e3 | VALID | - | ok | Partially Correct |
| v10_e1 | SIMULATION_FAILED | - | - | - |
| v10_e2 | INVALID | V10E2-U1:BLOCKED | - | - |
| v10_e3 | NEEDS_REVIEW | V10E3-S2:NEEDS_REVIEW | - | - |

Quarantined (not sent to InternVL/judge): v01_e1, v01_e3, v02_e2, v02_e3, v03_e2, v04_e2, v04_e3, v05_e2, v05_e3, v06_e3, v07_e3, v08_e3, v09_e1, v09_e2, v10_e1, v10_e2, v10_e3

**v04_e2 blockers:**
- Simulator cannot implement or verify this requirement

**v05_e2 blockers:**
- Simulator cannot implement or verify this requirement

**v05_e3 blockers:**
- Simulator cannot implement or verify this requirement

**v10_e2 blockers:**
- Simulator cannot implement or verify this requirement
