# AGENTS.md — OpenCode Global-Skill-Driven Rules for Himagiri

> Place this file at the repository root as `AGENTS.md` (OpenCode loads it automatically on every session; it also works across Claude Code, Cursor, and Codex).

---

## 1. Mandatory Global Skills Protocol (OpenCode)

OpenCode discovers skills from **global directories** (`~/.config/opencode/skills/`, `~/.claude/skills/`, `~/.agents/skills/`) and project directories (`.opencode/skills/`, `.claude/skills/`, `.agents/skills/`).

### Skill-First Execution Rules
1. **Always check available skills before acting.** At the start of every non-trivial task, inspect the skill descriptions surfaced by OpenCode's native `skill` tool and invoke every applicable global skill via `skill(name="<skill-id>")` **before** writing code, modifying schemas, running reviews, or generating deliverables.
2. **Load bundled skill resources.** When a skill returns supporting paths (`references/`, `scripts/`, `assets/`), read the relevant files before implementing.
3. **Chain multiple skills on cross-cutting tasks.** If a task spans multiple domains (e.g., building a FastAPI settlement endpoint + Next.js UI + tests + security audit), activate each matching global skill in sequence rather than stopping at one.
4. **Verify installed global skills when unsure.** If you need to confirm which global skills exist on this machine, run:
   ```bash
   ls -1 ~/.config/opencode/skills ~/.claude/skills ~/.agents/skills 2>/dev/null
   ```
5. **Precedence rule:** Follow loaded global skill instructions strictly, **except** where a generic skill conflicts with Section 3 (Himagiri Technical, Financial & Nepal Regulatory Invariants). **Section 3 always wins.**

### Task-to-Global-Skill Routing Matrix
Match the current task to any installed global skill in these categories and call `skill(name="...")` first:

| Task Type | Invoke Any Installed Global Skill Matching… |
| :--- | :--- |
| **Architecture & Planning** | Planning, architecture, system-design, ADR, spec-writing, or `plan` mode skills |
| **Backend & APIs** | Backend, Python, FastAPI, SQLAlchemy, REST/webhook design, or performance skills |
| **Frontend & PWA** | Frontend, React, Next.js, Tailwind CSS, UI/UX design-system, or accessibility skills |
| **Database & Migrations** | PostgreSQL, SQL, Alembic, schema design, indexing, or RLS skills |
| **Security & Compliance** | Security-review, auth/authz, OWASP, secrets scanning, or static-analysis skills |
| **Testing & QA** | Unit-test, integration-test, TDD, Playwright/browser QA, or debugging skills |
| **Code Review & Refactoring** | Code-review, clean-code, refactoring, or lint/typecheck skills |
| **Docs, PDFs & Diagrams** | PDF, HTML/CSS print, Mermaid/SVG diagrams, technical writing, or Markdown skills |
| **Git, Releases & Ops** | Git commit/PR, changelog, CI/CD, Docker, or Linux/deployment skills |

---

## 2. Project Context & Architecture (Himagiri)

**Himagiri** is a B2B trade corridor, shared-cargo LTL logistics, and credit-data operating system for Nepal's **Birgunj–Kathmandu** corridor (starting in hardware & electricals: wires/cables, switchgear, CPVC/uPVC pipes, TMT steel rod, fasteners).

### Standardized Stack (Phases A–D)
- **Architecture:** Lean modular monolith — **no Redis, Kafka, or Kubernetes** in Phases A–D.
- **Core 5 Modules:**
  1. `Identity & PAN/VAT KYC` (dealer-tier rate gating, Electronic Commerce Act 2081 seller contracts)
  2. `Catalog & Orders` (Tally/BUSY Excel/CSV import, SKU-specific unit conversions: `kg`/`coil`/`bundle`/`piece`/`foot`)
  3. `Zone LTL Pooling Engine` (fixed weekly cutoffs, compatible-category pooling, capped at 2–3 adjacent Kathmandu drop zones like Kalanki–Balkhu or Teku–Tripureshwor, mini-truck split)
  4. `Compliance & Docs Generator` (Bilty PDF, DRI VCTS manifest, Photo+OTP Proof of Delivery)
  5. `Udharo Ledger & Exports` (invoice-linked dealer/site ledger, one-click Tally/BUSY export, consented 12-month bank credit packager)
- **Backend:** Python 3, **FastAPI**, **SQLAlchemy 2**, **Alembic**.
- **Database & Queue:** **PostgreSQL 16** (primary store + `SKIP LOCKED` transactional outbox table; **hosted in Nepal** for bank/data-residency compliance) + **Object Storage** (immutable Bilty PDFs, POD photos, signed PAN/VAT contracts).
- **Frontend:** **Next.js (App Router, TypeScript, Tailwind CSS) PWA** — zero app install, phone-OTP login, `Noto Sans Devanagari`, tabular `NPR` numerals.
- **Channels:** Anchor Supplier Web Console + Mobile PWA + WhatsApp Business Interface. **No Contractor App** (contractors stay on read-only WhatsApp quotes/site ledgers). Defer Viber unless explicitly requested by an anchor.

---

## 3. Non-Negotiable Technical, Financial & Nepal Regulatory Invariants

Any code, migration, or PR that violates these rules **must be rejected**:

1. **Exact Money Representation:** Store all currency in `BIGINT` paisa or `NUMERIC(14, 2)`. **Never** use `FLOAT`, `DOUBLE`, or JavaScript `number` for monetary math.
2. **Idempotent Financial Writes:** Every order, ledger, and settlement mutation endpoint must require and enforce an `Idempotency-Key`.
3. **Double-Entry Ledger Integrity:** Enforce `SUM(amount) = 0` per journal entry. Strictly separate `agency` (`2300 Freight clearing`) from `principal` (`5000 Carrier cost`).
4. **PostgreSQL Row-Level Security (RLS):** Enable **both** `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` on tenant-scoped tables, and **always test RLS as a non-superuser database role**. Wholesalers' downstream contractor lists must remain strictly invisible to anchor suppliers.
5. **Time & Nepali Localization:** Store all timestamps in **UTC**. Use a deterministic **BS ↔ AD** lookup table (never approximate offsets) and normalize Devanagari digits (`०–९` → `0–9`) at API ingress.
6. **Mandatory Dispatch & Delivery State-Machine Guards:**
   - Block transition to `sealed` / `in_transit` without **both** a valid declared-value `insurance_certificate` (Civil Code 2074 s606) and `VCTS` acknowledgement.
   - Enforce **prepaid LTL freight gate** (cleared via ConnectIPS / Fonepay / bank confirmation or `cheque_cleared` → `funds_cleared`) before releasing pooled dispatch.
   - Hold offline driver POD uploads in `delivered_pending_verification` until server-verified (Photo + OTP).
7. **NRB & Statutory Boundaries:**
   - **No self-custodied escrow or wallet** (NRB Payment-Related Work Licensing Policy 2079 / 2023): agency settlement from load 21+ must run through a licensed commercial bank's tripartite escrow/nodal account or an NRB-licensed PSP.
   - **No balance-sheet lending** and **no official VAT billing inside Himagiri** (sellers keep IRD-listed VAT invoicing in TallyPrime/BUSY).
   - Enforce PAN/VAT seller verification and written/electronic agreements per Nepal's **Electronic Commerce Act, 2081 (2025)**.
8. **AI Safety Boundary:** AI is strictly limited to **human-confirmed** tasks (such as WhatsApp order-book photo parsing). **Never** build autonomous AI money movement, freight pricing, load approval, detention payout, or credit decisions.

---

## 4. Coding, Testing & Repo Hygiene

- **Test before claiming done:** Run backend tests (`pytest`, including non-superuser RLS tests and ledger zero-sum tests) and frontend checks (`tsc --noEmit`, lint, build) after every change.
- **Keep canonical docs safe:** Never overwrite canonical `*_source.html` specification files via PDF build scripts (`md2pdf.py` or WeasyPrint scripts).
- **Keep the repo root clean:** Store temporary AI-generated plans, scratchpads, or investigation notes in `history/` rather than cluttering the repository root.
- **Lazy-load large references:** Only read companion spec docs (`Himagiri_System_Design_source.html`, `Himagiri_Business_Model_source.html`) when the task directly touches that domain.
- **No silent assumptions:** If a requirement conflicts with an invariant in Section 3 or lacks a required compliance parameter (e.g., PAN/VAT rule, bank escrow contract term), stop and flag it explicitly before implementing.
