# Telco Troubleshooting Agent — Codex Instructions

## Project Goal

Build a general telecom troubleshooting agent for Track B Phase 1 of the
ITU/Zindi Telco Troubleshooting Agentic Challenge.

The public Phase 1 benchmark contains 50 questions covering:

- topology reconstruction
- service/path tracing
- fault localization

The final implementation should solve these tasks from the natural-language
question and evidence obtained from the benchmark CLI environment.

The goal is NOT to optimize for known question IDs or memorize benchmark
answers. The goal is to build a general troubleshooting architecture.


## Workspace Layout

This Git repository is:

telco-troubleshooting-agent/

The original benchmark is located one directory above at:

../Track B/

Important benchmark resources:

../Track B/server.py
../Track B/data/Phase_1/test.json
../Track B/question_limits_config.json

The benchmark server normally runs at:

http://127.0.0.1:7860


## Modification Boundary

All implementation changes MUST remain inside this repository:

telco-troubleshooting-agent/

Do NOT modify:

../Track B/
../Track A/
../submission/

The benchmark environment should be treated as read-only.


## Critical Anti-Leakage Rules

The public question file may be inspected:

../Track B/data/Phase_1/test.json

The solver MUST NOT inspect or use:

../Track B/data/Phase_1/gt_phase1.csv

or any other file containing expected answers.

Do NOT:

- open it;
- cat it;
- grep it;
- search it;
- summarize it;
- use it while debugging;
- copy values from it;
- use another script to reveal its contents.

Do NOT inspect or reuse the benchmark's reference/OpenClaw agent or skill
implementations to derive troubleshooting logic.

Do NOT directly inspect raw command-output files under devices_outputs to
solve questions.

Network state used by the solver should come through the benchmark CLI server.

Ground truth may eventually be used only by a SEPARATE blind evaluator after
a prediction has already been generated.

Such an evaluator must reveal only information such as:

Q1 PASS
Q2 FAIL
...
Accuracy: 42/50

It must not reveal the expected answer to the implementation agent.


## No Hardcoding

Do NOT implement logic such as:

if question_number == 11:
    ...

or:

if 7 <= question_number <= 16:
    use_path_solver()

Question IDs are allowed only for:

- loading the public question;
- selecting the corresponding benchmark scenario;
- identifying results in logs/evaluation.

Solver workflow selection must depend on the meaning of the question, not its
ID.

Do NOT hardcode:

- expected paths;
- expected faults;
- scenario-specific device mappings;
- question-specific destination IPs;
- known benchmark answers.


## Existing Architecture

The current implementation contains components including:

- `cli_tool.py`
- `network_parsers.py`
- `path_graph.py`
- `run_path.py`

The current V0.3 path workflow follows this design:

Natural-language question
        |
        v
LLM parses task
        |
        v
resolve destination IP if needed
        |
        v
routing-table lookup
        |
        v
deterministic route parser
        |
        v
LLDP lookup
        |
        v
deterministic neighbor parser
        |
        v
update structured LangGraph state
        |
        +---- repeat until destination

Important design principle:

LLM:
- understands natural-language tasks;
- handles semantic ambiguity;
- may assist when deterministic evidence is genuinely incomplete.

Python:
- parses deterministic CLI output;
- performs IP/network calculations;
- enforces networking invariants.

LangGraph:
- manages workflow;
- stores structured state;
- controls loops, fallbacks and transitions.

Avoid sending large raw CLI outputs repeatedly through LLM message history.


## Current Known Results

The current structured path solver has successfully solved:

- Q7
- Q8
- Q9
- Q10

The current known failure is Q11.

Observed Q11 behavior:

Beta-Node-03
    ->
Beta-Axis-02

At Beta-Axis-02:

display ip routing-table

returns:

HTTP 403
"No permission to perform the operation"

This must be treated as a GENERAL degraded-information / unavailable-routing
case.

Do NOT special-case Q11.


## Architecture Direction

The final system should conceptually look like:

question
   |
   v
semantic task classifier
   |
   +----------------+----------------+
   |                |                |
   v                v                v
topology         path             fault
workflow         workflow          workflow
   |                |                |
   +----------------+----------------+
                    |
                    v
            benchmark formatter

Do not force every task through one giant ReAct loop.

Reusable networking utilities should be shared where appropriate.


## Path Solver Principles

For normal path tracing:

1. determine source device;
2. determine destination IP/interface;
3. inspect current device routing;
4. perform longest-prefix matching deterministically;
5. determine outgoing interface / next hop;
6. map outgoing interface to a directly connected neighbor;
7. append only verified adjacent devices;
8. repeat until the destination is reached.

Every consecutive pair in a returned path should be supported by actual
network evidence.

Do not infer or skip intermediate hops.

When routing information is unavailable, enter a generic degraded-information
fallback rather than crashing or inventing the remaining path.


## Topology Solver Principles

Topology reconstruction should primarily use:

- link/neighbor status;
- LLDP;
- interface state;
- interface descriptions;
- ARP evidence where required by the task.

Some questions may prevent querying the target device directly.

The architecture must therefore support reconstructing target links from
surrounding devices.

Do not assume every topology task can query the target node.


## Fault Solver Principles

Fault tasks may involve both routing and port faults.

Fault reasoning should use observed configuration/state evidence and map it
to the fault categories specified in the question.

Do not merely ask the LLM to guess a fault from the symptom.

Prefer:

symptom
  ->
locate affected path/device
  ->
collect targeted evidence
  ->
deterministic checks where possible
  ->
LLM reasoning only where ambiguity remains
  ->
strict output formatter


## Supported Benchmark Question Families

Phase 1 public questions contain:

Q1-Q6:
topology reconstruction in the Beta/Gamma/Delta/Alpha network.

Q7-Q16:
path tasks in the same network.

Q17-Q28:
fault tasks in the same network.

Q29-Q33:
topology reconstruction in the PJ/PJGFA network family.

Q34-Q38:
path tasks in the PJ/PJGFA network family.

Q39-Q50:
fault tasks in the PJ/PJGFA network family.

These ranges may be used for testing/reporting only.

Do NOT use these numeric ranges for runtime workflow selection.


## Development Method

Work experimentally.

For each failure:

1. reproduce it;
2. inspect actual CLI evidence;
3. identify the GENERAL failure class;
4. implement the smallest general fix;
5. rerun the failed case;
6. rerun previously passing regression cases;
7. continue only when regressions remain healthy.

Do not create question-specific patches.


## Milestones

### Milestone 1 — Finish Beta/Gamma/Delta/Alpha path solver

Test and generalize path solving across the public Q7-Q16 set.

Known baseline:
Q7-Q10 pass.
Q11 currently exposes missing routing information.

Handle degraded/missing routing information generically.


### Milestone 2 — Generalize Path Solver to PJ/PJGFA

Test the same architecture on Q34-Q38.

Adapt to genuinely different CLI/vendor/network behavior only where required.

Do not create a second solver merely because device names differ.


### Milestone 3 — Topology Reconstruction

Implement a structured topology workflow.

Test:

Q1-Q6
Q29-Q33

Support both:

- directly queryable target nodes;
- reconstruction from surrounding nodes when target queries are unavailable.


### Milestone 4 — Fault Localization

Implement a structured fault-diagnosis workflow.

Test:

Q17-Q28
Q39-Q50

Categorize failures by general fault mechanism and implement reusable
diagnostic checks.


### Milestone 5 — Unified Agent

Implement semantic task classification.

The system should automatically choose:

- topology workflow;
- path workflow;
- fault workflow;

based on question meaning.

Provide one unified runner for arbitrary Phase 1 questions.


### Milestone 6 — Regression and Evaluation

Run every public Phase 1 question.

Requirements:

- no crashes;
- preserve earlier successful cases;
- report PASS/FAIL through a blind evaluator if ground-truth evaluation is
  available;
- report aggregate accuracy;
- report accuracy by task family;
- document remaining general failure modes.

Never expose ground-truth answers to the implementation process.


## Testing Expectations

When changing path behavior, always rerun earlier successful path cases.

When adding topology/fault workflows, ensure path regressions do not appear.

Prefer automated test/regression scripts over manually running every command
once the necessary infrastructure exists.


## Efficiency

Track:

- number of CLI calls;
- unnecessary device queries;
- invalid commands;
- LLM calls;
- token usage where available.

Avoid giant accumulated message histories.

Prefer compact structured state.


## Scope Discipline

Do NOT add technologies simply for portfolio value.

Avoid adding:

- RAG;
- vector databases;
- persistent memory;
- MCP;
- multi-agent orchestration;
- databases;
- web UI;

unless benchmark evidence clearly justifies them.

The project should remain understandable and focused on telecom
troubleshooting.


## Coding Quality

Keep implementation:

- modular;
- readable;
- typed where useful;
- easy to test;
- reasonably documented.

Do not rewrite working code without a concrete reason.

When introducing new parsers, test them independently before integrating them
into LangGraph.


## Git Safety

This directory is the implementation Git repository.

Do not modify or commit files belonging to the outer Hugging Face benchmark
repository.

Do not push changes to a remote unless explicitly asked.

Do not destroy existing tags or history.

Preserve the existing V0.3 checkpoint.


## When to Ask the User

Continue autonomously when a problem can be solved by:

- inspecting permitted files;
- running tests;
- querying the local benchmark;
- modifying implementation code.

Ask the user only when genuinely blocked by something requiring an external
decision, unavailable credential, unavailable service, or permission.

When blocked, report:

1. what is blocked;
2. what you tried;
3. what evidence you observed;
4. the smallest user decision/action needed.


## Completion Criteria

Do not claim completion simply because the code runs.

Before considering Phase 1 complete:

- all 50 public questions execute without crashes;
- workflow selection is semantic, not ID-based;
- no ground-truth leakage exists;
- no expected answers are hardcoded;
- topology/path/fault workflows exist;
- regression testing exists;
- evaluation metrics are reported;
- README documents architecture and usage;
- remaining failure classes are documented if accuracy is below 100%.
