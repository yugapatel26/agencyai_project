# Run minicpm_round1

| Experiment | Simulation verdict | Non-passing requirements | MiniCPM | Judge accuracy |
|---|---|---|---|---|
| v01_e1 | SIMULATION_FAILED | - | - | - |
| v01_e2 | SIMULATION_FAILED | - | - | - |
| v01_e3 | VALID | - | ok | Partially Correct |
| v02_e1 | VALID | - | ok | Partially Correct |
| v02_e2 | SIMULATION_FAILED | - | - | - |
| v02_e3 | VALID | - | ok | Partially Correct |
| v03_e1 | VALID | - | ok | Partially Correct |
| v03_e2 | INVALID | V03E2-S2:FAIL, V03E2-U1:BLOCKED | - | - |
| v03_e3 | VALID | - | ok | Partially Correct |
| v04_e1 | VALID | - | ok | Partially Correct |
| v04_e2 | VALID | - | ok | Partially Correct |
| v04_e3 | NEEDS_REVIEW | V04E3-S2:NEEDS_REVIEW | - | - |
| v05_e1 | VALID | - | ok | Partially Correct |
| v05_e2 | NEEDS_REVIEW | V05E2-S2:NEEDS_REVIEW | - | - |
| v05_e3 | VALID | - | ok | Partially Correct |
| v06_e1 | VALID | - | ok | Partially Correct |
| v06_e2 | INVALID | V06E2-U1:BLOCKED | - | - |
| v06_e3 | NEEDS_REVIEW | V06E3-S2:NEEDS_REVIEW | - | - |
| v07_e1 | VALID | - | ok | Partially Correct |
| v07_e2 | INVALID | V07E2-U1:BLOCKED, V07E2-U2:BLOCKED, V07E2-U3:BLOCKED, V07E2-U4:BLOCKED | - | - |
| v07_e3 | VALID | - | ok | Partially Correct |
| v08_e1 | VALID | - | ok | Partially Correct |
| v08_e2 | VALID | - | ok | Incorrect |
| v08_e3 | INVALID | V08E3-U1:BLOCKED, V08E3-U2:BLOCKED | - | - |
| v09_e1 | NEEDS_REVIEW | V09E1-S2:NEEDS_REVIEW | - | - |
| v09_e2 | SIMULATION_FAILED | - | - | - |
| v09_e3 | INVALID | V09E3-S1:FAIL, V09E3-S2:FAIL | - | - |
| v10_e1 | VALID | - | ok | Partially Correct |
| v10_e2 | SIMULATION_FAILED | - | - | - |
| v10_e3 | VALID | - | ok | Partially Correct |

Quarantined (not sent to MiniCPM/judge): v01_e1, v01_e2, v02_e2, v03_e2, v04_e3, v05_e2, v06_e2, v06_e3, v07_e2, v08_e3, v09_e1, v09_e2, v09_e3, v10_e2

**v03_e2 blockers:**
- Simulator cannot implement or verify this requirement

**v06_e2 blockers:**
- Simulator cannot implement or verify this requirement

**v07_e2 blockers:**
- Simulator cannot implement or verify this requirement

**v08_e3 blockers:**
- Simulator cannot implement or verify this requirement
