# Development Notes

## Milestone 1 — structured path degradation

- Reproduced the known Q7 baseline and Q11 HTTP 403 failure.
- Added a structured CLI exception and graph transition for unavailable routes.
- Added deterministic static-route LPM from running configuration.
- Added next-hop-to-interface subnet mapping and directly connected fallback.
- Q11, Q12, and Q15 now traverse denied route-table hops without special cases.
- Q7-Q10 remained healthy after the changes.

## Milestone 2 — PJ/PJGFA paths

- Corrected IP-only source parsing and local destination ownership checks.
- Added ARP mapping from Vlanif/Vbdif to physical ports.
- Added tenant-VRF lookup, VXLAN recursion, recursive service next hops, and
  forwarding-state-aware loop detection.
- Added Eth-Trunk member and description fallbacks.
- Rejected verbose LLDP section headers that resemble neighbor rows; Q38 now
  resolves the aggregate member through its interface description.
- Q34 and Q37 reach the verified destination owner. Q35 and Q38 reach the
  description-identified external peer. Q36 reaches a non-queryable cross-domain
  alias and remains a partial path.

## Milestone 3 — topology

- Added an independent LLDP-first topology graph.
- Added UP-description parsing and reverse reconstruction using surrounding
  devices.
- Added target-IP/surrounding-ARP correlation for denied targets.
- Q1-Q6 and Q29-Q33 all execute. Alias-only L2 links and aggregate/member
  duplicates remain review areas for Q29-Q33.

## Milestone 4 — faults

- The original general ReAct baseline crashed on invalid commands and used
  roughly 36k tokens on Q17.
- LLM-facing CLI errors are now recoverable.
- Added a dedicated compact fault-inspection tool and fault-only graph.
- Q17-Q28 and Q39-Q50 were exercised, and every fault question completed.
- Added strict device/reason/format validation and route-prefix normalization.
- Repeated Q24 and Q39 runs exposed differing LLM conclusions from the same
  scenario. The selected Gemini model ignores temperature controls, so fault
  determinism remains an explicit review area rather than a hidden assumption.

## Milestones 5–6 — unified execution

- Added semantic, question-text-based workflow selection.
- Added a unified runner, per-question CLI/LLM counters, bounded rate-limit
  retries, and a crash-isolating incremental regression runner.
- A unified Q1-Q50 execution completed 50/50 without crashes. Final
  post-change family regressions also completed topology 11/11, path 15/15,
  and fault 24/24.
- The final family regressions used 1,269 CLI calls and 146 LLM attempts in
  total. Reverse topology used 133 calls per inaccessible target, while the
  fault family dominated LLM attempts and elapsed time.
- Ground-truth accuracy is intentionally not reported from development because
  the implementation process must not inspect expected answers.
