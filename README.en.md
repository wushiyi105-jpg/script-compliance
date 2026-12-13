# Script Compliance (话术合规)

Generate and check in one tool: every live-commerce line is scanned against a six-family
blacklist, deterministic facts fix hit positions, severity and disposition, and the runtime model
rewrites only inside that evidence. The rewritten draft is rescanned by the same rules to produce an
original-versus-compliant comparison sheet.

This repository is an independent project in batch `next40-20261210`, not a generic chat wrapper.

## Stage

Stage C is complete: seven read-only evidence tools, tool-or-final planning (max 5 steps,
at least one successful tool before final), confirmation-time replay of every observation
content and SHA, BYOK local settings, seven UI pages, nine desktop/mobile screenshots and an
85/100 self-check. Real-model rewrite quality is not claimed.

## Core model task

> Rewrite violating lines from the hit evidence and pass rule re-review.

Formal artifact: original-versus-compliant comparison sheet.

## Deterministic facts

| Rule | Category | Severity | Disposition | Reference |
| --- | --- | --- | --- | --- |
| RX-EXTREME | Extreme wording | High | Rewrite | Advertising Law art. 9 |
| RX-MEDICAL | Medical claim | Blocked | Rewrite | Advertising Law art. 17 |
| RX-ABSOLUTE | Absolute promise | High | Rewrite | Advertising Law art. 28 |
| RX-PRICE | Price misleading | High | Rewrite | Pricing Law art. 14 |
| RX-PRIVATE | Off-platform trade | Blocked | Delete | Platform live rules 5.3 |
| RX-DISPARAGE | Disparaging rivals | High | Rewrite | Anti-unfair-competition Law art. 8 |

Scanning is NFKC + lowercase, longest match first, non-overlapping, with hit ids `H-line-index`.
Sample: 12 lines, 14 hits, 9 violating lines (8 rewrite, 1 delete), 3 blocked, compliance rate 25%.

## Gates (18 checks)

Structure, coverage of lines/rewrites/checklist, program consistency, evidence traceability,
number retention (prices and specs must survive), rewrite rescan with zero hits, and blocking of
review-evasion advice or false platform endorsement.

## Quick start

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
python -m script_compliance intake --input examples/script-compliance-case.json --out draft.json
export LLM_BASE_URL=http://127.0.0.1:8000/v1 LLM_MODEL=your-model
python -m script_compliance run --input examples/script-compliance-case.json
uvicorn script_compliance.iface.web:app --reload
```

## Author

Seraphina Quinn · GitHub @wuSeraphina Quinn105-jpg · MarlysVervaeke@outlook.com
