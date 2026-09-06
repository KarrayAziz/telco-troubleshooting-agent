# Telco Troubleshooting Agent

A structured Track B Phase 1 solver for topology reconstruction, service-path
tracing, and fault localization. Runtime workflow selection is based on the
meaning of the question, never its benchmark ID.

## Architecture

```text
question -> semantic classifier
              |-- topology graph -> LLDP -> descriptions -> reverse IP/ARP
              |-- path graph     -> route LPM -> LLDP/ARP -> next hop
              `-- fault graph    -> compact targeted evidence -> reasoning
```

The LLM extracts natural-language intent and resolves genuine diagnostic
ambiguity. Python performs route parsing, longest-prefix matching, subnet and
ARP calculations, interface/aggregate mapping, evidence validation, and strict
formatting. LangGraph owns workflow state, loops, tunnel recursion, degraded
fallbacks, and transitions.

The path workflow supports:

- normal hop-by-hop routed paths;
- denied routing tables via configured static routes;
- directly connected degraded destinations;
- VLAN/VBD-to-physical egress resolution through ARP;
- tenant VRF lookup and recursive VXLAN/VTEP underlay traversal;
- Eth-Trunk member resolution;
- interface-description adjacency when LLDP omits system names.

The topology workflow prefers direct LLDP, then UP interface descriptions. If
the target is not queryable, it correlates surrounding LLDP/descriptions and
target interface IPs with surrounding ARP tables. The device registry in the
public benchmark server is used only as query inventory, never as topology.

The fault workflow exposes compact per-device evidence instead of accumulating
full raw configurations in model history. It validates device names, allowed
fault reasons, semicolon formatting, and route-destination fields.

## Usage

From this repository, with the benchmark server running on port 7860 and the
Gemini credential in `.env`:

```bash
uv run python run.py 7
uv run python run_path.py 11
uv run python run_topology.py 30
uv run python run_fault.py 17
uv run python run_regression.py --questions 1-50 --output eval_results/regression_results.jsonl
```

The implementation reads public questions from `../Track B/data/Phase_1/test.json`.
It does not read ground truth, reference-agent code, or raw `devices_outputs`.

## Testing

```bash
uv run python -m unittest discover -s tests -v
```

Parser tests cover operational/static route LPM, interface subnet mapping,
ARP, VPN/VLAN mappings, LLDP, descriptions, aggregate membership, and
interface-address normalization. The current suite contains 14 tests.

The latest public execution completed all 50 questions without a crash:

- topology: 11/11 executed;
- path: 15/15 executed;
- fault: 24/24 executed.

These are execution results, not ground-truth PASS results. Accuracy remains
unknown until a separate blind evaluator compares predictions without exposing
expected answers to the implementation process.

## Known review areas

- Some PJ/PJGFA outputs expose non-queryable planning aliases such as
  `BorderLeaf2` or `PJlAN-01`. Description evidence is retained, but cross-domain
  continuation beyond an alias may be partial.
- Reverse topology recovery can observe both an aggregate and its physical
  member as the same adjacency. The formatter currently preserves independently
  evidenced interfaces; aggregate/member collapsing deserves benchmark review.
- Fault conclusions use deterministic compact evidence plus LLM reasoning.
  Repeated runs exposed variation in some conclusions because the selected
  Gemini model uses fixed sampling defaults. A blind evaluator is still
  required to measure accuracy and expose only PASS/FAIL summaries.
- Gemini free-tier request quotas can require bounded 20-second retries during
  full regression runs.
