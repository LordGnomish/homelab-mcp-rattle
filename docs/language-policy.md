# Language policy — LordGnomish/homelab-mcp-rattle

Decided by the owner on 2027-01-01. Recorded here together with `docs/language-roster.json`.
Base for the roster: main `a3185c81490be835872afd89605980478d89ad7a`. This change is a draft pull
request only; nobody merges it, and it grants no exception and no gate.

## 1. Primary language: Rattle
Rattle is the primary language of this repository. New program source is written in Rattle (`.rt`).

## 2. Rust: documented temporary gap only
Rust is allowed only as a documented temporary gap. Every Rust entry in the roster must name:
- the missing Rattle feature or boundary (`gap`),
- an `owner`,
- an `exit_date` (YYYY-MM-DD), proposed no later than 2027-06-30 and marked as proposed until the
  acting architect confirms it. Default owner for such gaps: `acting architect (Dot)`.

## 3. Python: tests and CI only; product/runtime Python is migration debt
Python is allowed only for tests and CI. Existing Python that is product or runtime code is
migration debt: it stays for now, gets no new runtime work, and is planned for migration.
Migration debt is not a test. Like Rust gaps, every migration-debt entry carries `gap`, `owner`
and `exit_date`.

## 4. Upstream Rattle: research preview, not security audited
Upstream Rattle is a research preview and is not security audited. The owner accepts that risk:
we use it ourselves, and anyone else uses it at their own risk. This does not lower any QA,
main-protection or release gate.

## 5. Roster classes and roles
`docs/language-roster.json` records what is there, path by path, in the order git lists them.

Classes (`class`):
- `native` — Rattle source (`.rt`), and files that are not program source in another language
  (docs, data, fixtures, configuration, workflows, build/lock files, proofs, licences).
- `generated` — a file made from Rattle source by a generator, not written by hand; must carry
  `made_from` (the Rattle source path) and `recipe` (the command that makes it).
- `temporary-gap` — program source written in Rust, Python or another language: product code,
  migration debt, or test/CI code.

Roles (`role`):
- `rattle-source` — hand-written Rattle.
- `generated-from-rattle` — generator output from Rattle.
- `rust-test` — Rust used for tests.
- `python-test-ci` — Python used only for tests and CI.
- `migration-debt` — existing product/runtime Python; stays, no new runtime work, planned migration.
- `temporary-rust-boundary` — Rust product/runtime code standing in for a missing Rattle feature.
- `not-program-source` — docs, data, configuration, workflows, build/lock files, licences, etc.

Entries with role `temporary-rust-boundary` or `migration-debt` must also carry `gap`, `owner` and
`exit_date`.

## 6. Inventory only — no gate, no self-exception
The roster is inventory only. It grants no exception, and no gate enforces it yet. An approved
exception can only come first on the protected base, from the owner and an independent reviewer;
a pull request cannot excuse itself.

## 7. Gap groups on this base
On main `a3185c81490be835872afd89605980478d89ad7a` there are no `.rt` files, no `.rs` files and no
product/runtime Python (all Python is test/CI), so there are no gap groups yet.

| Gap group | Missing Rattle feature / boundary | Owner | Exit date | Status |
|---|---|---|---|---|
| — none on this base — | — | — | — | — |

When a `temporary-rust-boundary` or `migration-debt` entry appears, its row must be added here and
in the roster with `gap`, `owner` (`acting architect (Dot)`) and a proposed `exit_date` no later
than 2027-06-30, marked proposed until the architect confirms it.
