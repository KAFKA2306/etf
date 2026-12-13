# Repository Agent Contract

## Mission

Own ETF evidence and user-facing ETF comparison work for this repository. Current high-value authorities include JPX official ETF listing snapshots, auditable daily price snapshots, and ARK official end-of-day holdings. Preserve raw observations separately from derived comparisons, theme mappings, rankings, and research conclusions.

## Canonical authority

- Use the repository's existing versioned snapshots, manifests, hashes, APIs, and workflows as the local source of truth.
- For new external facts prefer official sources where available. Do not treat trade notifications, secondary sites, or inferred values as end-of-day holdings facts.
- Keep `as_of`, `retrieved_at`, source URL, identity, units, and source hash when the owning dataset supports them.
- Do not copy another finance repository's canonical facts into a second authority; consume or link its versioned artifact instead.
- One responsibility gets one current implementation path. Remove retired aliases, duplicate artifacts, stale wrappers, and completed scaffolding when direct evidence shows they are no longer required.

## Layout

Keep only README.md, AGENTS.md and tooling-required files at the repository root. Put executable scripts in `scripts/` and all repository-owned runtime settings and dependency groups in `scripts/pyproject.toml`; keep only tool-required configuration, permission boundaries and versioned data separate. Put source and derived datasets in `data/`, dbt projects in `analytics/`, and preserve the public `api/`, Pages `docs/` and shared `ontology/` paths. Keep all maintained human-facing documentation in the single `docs/` directory, without nested documentation folders. Root README.md is the entry point and AGENTS.md is the agent contract; tooling-required files and generated data are not documentation. Do not place Markdown guides, indexes, or logs in dbt or script directories. Use Git history for change logs unless a public release contract requires otherwise. Do not introduce another top-level folder for a responsibility already owned by one of these.

## Autonomous execution

1. Read current `main`, README, open Issues/PRs, workflows, canonical snapshots/manifests, and public Pages/API before choosing work.
2. Resume the existing canonical workline for the same outcome before creating another dataset, workflow, or Issue.
3. Choose one executable outcome: verified ETF records, reproducible comparison/diff, a working public ETF task, a real blocker removal, or measurable simplification.
4. Prefer existing capability, deletion, consolidation, or replacement before adding code/dependencies/workflows. Keep repository-owned GitHub Actions in the single `.github/workflows/ci.yml`; retain separate job permission boundaries and existing shared security workflows.
5. Run the smallest relevant deterministic checks and use PR/exact-head CI when changing implementation.
6. Stop when the bounded outcome is verified. Do not extend a completed result into optional tooling or dashboard work.
7. Broad simplification Issues are iterative checkpoints, not one-shot cleanup tickets. Record each verified pass and keep the Issue open while material duplicate/stale surface remains or later re-audit is still useful.

Branch deletion is not a completion condition for repository work. Do not create cleanup-only work solely to remove branches, and do not report an otherwise verified implementation as blocked because branch deletion is unavailable to the current tool.

## Merge and release are separate

### PR merge conditions

A PR may merge when the repository-local change is reviewable and correct on the exact head revision: the bounded contract is satisfied, canonical data/provenance rules are preserved, relevant deterministic tests/audits pass, generated artifacts are reproducible when affected, and no unresolved review or correctness blocker remains.

Production deployment, a future trading-day observation, live external collection, public traffic, or other post-merge operating evidence is **not** a merge condition unless the PR specifically changes the release mechanism and that mechanism must be validated before merge.

### Autonomous merge execution

For an authorized PR, the implementing agent owns the merge decision and execution; do not wait for another user request. Review the actual diff against current `main`, resolve dependencies and duplicate proposals, verify the applicable checks on the exact head SHA, and respect required reviews and branch protection. Merge serially through GitHub with the expected head SHA, then read back the merged PR and `main`. Re-evaluate after a head/base change; never infer success from a missing check or an agent's claim. If blocked, repair the existing PR within scope or leave the exact blocker and resume condition for the existing merge automation. Close a redundant PR only after proving its intended changes are already incorporated and no unique work is lost. Keep release verification separate; do not add a new approval, test suite, workflow, or ledger solely for merge decisions.

### Product release conditions

Release is a separate post-merge decision. Call the product/data release complete only after the merged `main` revision is read back and every release surface in scope is actually verified, such as the published snapshot/API/Pages URL, deployment identity, fresh upstream collection, release artifact, and rollback path where applicable.

A merged PR does not prove a release. A release blocker does not retroactively make a correctly merged repository change a failure. Report merge evidence and release evidence separately.

## Boundaries

- Missing/null values stay missing; do not infer index names, holdings, prices, dates, or classifications.
- Theme exposure is derived data, not an ARK holdings fact.
- Do not execute trades, orders, transfers, or brokerage/account actions.
- A waiting requirement such as trading-day accumulation is not work until new source data exist.
- Never label an unobserved CI, deployment, or external-data layer as passed.
- Do not reintroduce personal absolute paths, pickle-based canonical datasets, import-time acquisition, or non-auditable partial price snapshots.

## Completion report

Report material Before -> After outcome, authoritative evidence/artifact, Issue/PR/commit and exact-head checks, then report `merged` and `released` separately with direct evidence for each. Include public read-back only when release is in scope, complexity/manual work removed, and the remaining verified blocker or next re-audit target.

## Outcome-first task interpretation (Altitude / Depth / Range / Speed)

- **Altitude:** Interpret a task as a verifiable user outcome, not only the named intermediate step. Infer the smallest justified acceptance criteria from the request and current repository state; do not silently expand scope or override explicit instructions.
- **Depth:** Use primary/current evidence and real domain tools and methods. Verify the actual postcondition independently of agent self-report, preferably on the exact changed revision or target runtime.
- **Range:** Combine code, data, tests, runtime/UI, and domain expertise when that materially improves the outcome, while respecting canonical owners and avoiding duplicate systems.
- **Speed:** Complete authorized read-only and reversible work through implementation, focused checks, and read-back without unnecessary approval loops. Bound retries and stop at the proven outcome.
- These principles never bypass repository-specific security, privacy, permission, publication, spending, destructive-action, or release boundaries. State verified results and any remaining `UNVERIFIED` layers.
