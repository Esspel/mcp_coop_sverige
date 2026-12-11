# CDS ID26 Recipe Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **User overrides (2026-12-10):** execute inline in one session; **do not commit or push** — the template's commit steps are replaced with build/verify gates. Ponytail full: smallest diff that passes the spec; no new deps, no new abstraction layers beyond the token CSS the spec requires.

**Goal:** Rebuild the recipe viewer's styling on verified CDS ID26 tokens/components (local faithful reproduction) and visually verify at 375/768/1280 × ID26 light/dark against Storybook.

**Architecture:** `coop-theme.css` becomes a 3-layer token file (primitive values from `docs/design/tokens/cds-id26-tokens.json` → `--cds-semantic-*` → component rules), keeping official token names. Viewer logic (`callServerTool` calls, state) is untouched; only semantics/markup minimally change. Official `@coop/*` packages are uninstallable (private Azure feed, React ≥19.1 vs app's 18.2) — spec §1.

**Tech Stack:** React 18.2, Vite 5 single-file, Tailwind 4, `@openai/apps-sdk-ui`, Python MCP server (`src/coop_mcp/`).

**Spec:** `docs/design/CDS-IMPLEMENTATION-SPEC.md` (includes §15 verification addendum) + `docs/design/tokens/cds-id26-tokens.json`.

## Global Constraints

- Coop Sans Variable only; no Arial/Inter/system-font design choices (generic `sans-serif` keyword allowed only as last-resort fallback). Spec §5.3.
- ID26 selectors exactly: light `.theme-id26-light`, dark `.theme-dark.theme-id26-dark` on `<html>`; base `:root` = classic light layering per spec §3. `mcp-app.tsx:66-83` already toggles these — do not change it.
- No invented tokens: values come from `cds-id26-tokens.json` or are marked `[inferred]` in a comment + spec §14. No category colour themes, no invented shadows, no invented hover hexes (interaction overlay model, spec §5.1).
- Field heights 40px (medium) / 48px (large search/hero field); Badge 23px sm / 27px md; button group gap 8px. `--cds-sizing-md:40px`, `--cds-sizing-lg:48px` (artifact).
- Touch targets ≥44px (project profile; CDS `--cds-utility-touch-target-min` is 24px — project rule wins). WCAG 2.1 AA: contrast ≥4.5:1 normal, visible 2px `:focus-visible`.
- Preserve: MCP Apps bridge, all `callTool` flows (search/get_recipe/scale_recipe/compare_recipes), error/loading behaviour, single-file build, `ui://coop/recipe-viewer` URI. No mock data.
- Microcopy: Swedish, sentence case, never blame the user, always offer recovery (`.ux-profile.md`).
- Do not commit or push.

## Review Focus

1. **ID26 dark rendered with classic values** (canvas `#1A1714` instead of `#000000`) — the old stand-in bug; a dark screenshot must show near-black canvas. Pinned in Task 6 theme toggle check.
2. **Host theme never arrives** (iframe without `onhostcontextchanged`) — viewer must still follow `prefers-color-scheme`; do not delete the media-query fallback. Task 1 keeps it.
3. **Dark-mode text on brand green buttons in category-coloured cards** — category themes deleted; verify card title/body contrast in dark screenshot (Task 6).
4. **375px overflow from comparison table / filter grid** — table must scroll inside card, filters stack; screenshot at 375 (Task 6).
5. **Search clear button steals focus or Escape submits the form** — clear keeps focus, Escape clears without submit (Task 4).

---

### Task 1: Token layer rebuild in coop-theme.css

**Files:**
- Modify: `src/coop_mcp/ui/src/coop-theme.css` (whole file rewrite; keep `@import "tailwindcss";` + `@source` at top, `@font-face` block, `*` reset, body/base rules)
- Consume: `docs/design/tokens/cds-id26-tokens.json` (383 tokens/theme)

**Interfaces:**
- Produces `--cds-semantic-color-*`, `--cds-semantic-typography-*`, `--cds-spacing-*`, `--cds-border-radius-*`, `--cds-border-width-*`, `--cds-sizing-*` under `:root`, `.theme-dark`, `.theme-id26-light`, `.theme-dark.theme-id26-dark` selectors (ID26 overrides emitted as full resolved sets per theme — simplest correct layering locally).
- Thin bridge kept (Tasks 2–5 consume): `--color-bg-primary`, `--color-bg-secondary`, `--color-bg-tertiary`, `--color-text-primary`, `--color-text-secondary`, `--color-text-muted`, `--color-border-light`, `--color-border-medium`, `--color-border-focus`, `--color-danger`, `--color-success`, `--color-warning`, `--font-family-base`, `--font-size-*`, `--font-weight-*`, `--line-height-*`, `--space-*`, `--radius-*` — each pointing at a `--cds-*` token. Legacy `--coop-*` names deleted (grep shows only coop-theme.css-internal uses after Task 2).

- [ ] **Step 1: Generate token blocks from JSON** (script, run once, paste output — do not hand-edit values):

```bash
python -I -c "
import json
T=json.load(open('docs/design/tokens/cds-id26-tokens.json'))
def block(theme,sel):
    print(sel+' {')
    for k in sorted(T[theme]): print(f'  {k}: {T[theme][k]};')
    print('}')
print('/* ID26-light (resolved from Storybook CSS build 68cd5dff) */')
block('id26-light','html.theme-id26-light')
block('id26-dark','html.theme-dark.theme-id26-dark')
" > /tmp/id26-blocks.css
```

- [ ] **Step 2: Rewrite coop-theme.css:** header keeps `/* Coop Sverige theme ... */` comment updated to reference spec; layers: (a) base classic-light `--cds-*` values from the docs colour table only for tokens the bridge needs (subset, not all 383 — YAGNI; full ID26 stacks emitted per step 1 for themes the app activates); (b) `@media (prefers-color-scheme: dark)` block repointed at ID26-dark values for bridge vars (Review Focus #2); (c) `.theme-dark` = ID26-dark stack; (d) `.theme-id26-light` / `.theme-dark.theme-id26-dark` = generated stacks; (e) bridge aliases; (f) component rules — Tasks 2–5 mostly restyle here, keeping existing selectors (`.recipe-viewer .Button[...]`, `.recipe-card`, fields). **Delete:** `.theme-middag|frukost|efterratt|fika|vegetariskt|snabb` blocks, `.recipe-theme-*` rules, invented `--shadow-*` (replace usages with `border: 1px solid var(--cds-border-width-default) var(--cds-semantic-color-stroke-strong)` where a shadow was the only separation — grep `shadow-` in css/tsx first), invented hover hexes `--coop-green-hover/active`.
- [ ] **Step 3: Verify build**

Run: `npm --prefix src/coop_mcp/ui run build`
Expected: success; then `grep -c "theme-middag" src/coop_mcp/ui/dist/index.html` → `0`, and `grep -o "#000000" src/coop_mcp/ui/dist/index.html | head -1` → found (ID26 dark canvas present).

### Task 2: Component states — Button, Badge, Card, fields (CSS only)

**Files:**
- Modify: `src/coop_mcp/ui/src/coop-theme.css` (component rules section)

**Interfaces:**
- Consumes bridge vars from Task 1. Produces: Button theme states via interaction overlays — `:hover` adds `box-shadow: inset 0 0 0 999px #0000001A` (light) using `--cds-semantic-color-interaction-state-*` if present in artifact, else literal overlay from spec §5.1 with comment; `:active` `#00000033`. Badge `[data-variant="soft"]` heights 23px/27px by size. Card radius `var(--cds-border-radius-md)`, padding via tokens. Fields `min-height: var(--cds-sizing-md)` (40px), large search 48px.

- [ ] **Step 1: Grep current usages**

Run: `grep -rn "shadow-\|coop-green-hover\|theme-\|recipe-theme" src/coop_mcp/ui/src --include="*.tsx" --include="*.css" | grep -v coop-theme.css`
Expected: list every TSX usage to clean in Task 3/4 (category classes if any).

- [ ] **Step 2: Apply CSS changes** per Interface above; keep `.recipe-viewer .Button` mapping comments (solid+primary etc.) updated to CDS theme names.
- [ ] **Step 3: Build passes** (`npm run build`), no `undefined var` for `--cds-*` names used (spot-grep each var name exists in JSON artifact keys).

### Task 3: Local UI primitives alignment (Card/Text/Table/Select)

**Files:**
- Modify: `src/coop_mcp/ui/src/components/ui/Card.tsx`, `Text.tsx`, `Table.tsx`, `Select.tsx`

**Interfaces:**
- Consumes tokens from Task 1. Produces: Card padding `var(--cds-spacing-md)` (was `px-6 py-4`); Text `bold` → `font-bold` 700 for header weight (spec §5.3 supersedes >600 ban — update the comment), sizes mapped to `--cds-semantic-typography-body-*` vars; TableHead `scope="col"`; Select trigger `min-height: var(--cds-sizing-md)`, chevron `aria-hidden`.

- [ ] **Step 1: Edit the four files** (mechanical class swaps only, no API changes). Select.tsx component API is unused by RecipeViewer (it uses SDK Select) — limit changes to trigger height/token colours; do not build a new Select.
- [ ] **Step 2: Build + tsc**

Run: `npm --prefix src/coop_mcp/ui run build && npx --prefix src/coop_mcp/ui tsc --noEmit -p src/coop_mcp/ui/tsconfig.json`
Expected: both succeed.

### Task 4: RecipeViewer semantics — SearchField label/clear, live region, icons

**Files:**
- Modify: `src/coop_mcp/ui/src/widgets/RecipeViewer.tsx` (markup only; no `callTool` logic changes)

**Interfaces:**
- Consumes: token CSS from Tasks 1–2. Produces: search `<label>` visible text "Sök recept" tied to input (htmlFor/id, drop placeholder-as-label pattern), clear button (visible when query non-empty, `aria-label="Rensa sökning"`, keeps focus, Escape clears — `onKeyDown` on input), results count wrapped in `aria-live="polite"`, decorative `Icon` glyphs `aria-hidden` where duplicated by text, RecipeImage placeholder `aria-hidden` kept. Portion stepper: keep names, ensure 40px height via existing fields CSS (no markup change unless screenshot shows otherwise).

- [ ] **Step 1: Edit search form block** (`RecipeViewer.tsx:636-652`) and results-count text (`:800-810`); add `aria-hidden` to decorative icons in card meta (`:837,846,979,987`).
- [ ] **Step 2: Remove any `recipe-theme-*` classNames** found in Task 2 Step 1 grep.
- [ ] **Step 3: Build + tsc pass.**

### Task 5: Python-side check (no logic change expected)

**Files:**
- None modified unless build output path changed (it shouldn't).

- [ ] **Step 1: Run test suite**

Run: `python -m pytest -q` (repo root) — or the project's documented test command from `pyproject.toml`.
Expected: same pass/fail as before changes (baseline: run once before Task 1 edits if not already known; record result, compare after).
- [ ] **Step 2: Serve-app smoke** — build output is embedded by the server (`build_app`); confirm `dist/index.html` loads via existing entrypoint without errors in Task 6 browser run.

### Task 6: Visual verification (Phase 5) + ux-audit

**Files:**
- Create: screenshots under `docs/design/screenshots/` (gitignored or kept? — user decides; default: keep, they're deliverables per brief)
- Invoke: `vectorlab-ux-skills:ux-audit` skill at the end.

- [ ] **Step 1: Render headlessly.** No Playwright in repo. YAGNI order: (a) `npx playwright` if a browser is available locally; else (b) serve `dist/index.html` via `vite preview` + screenshots with any installed headless Chrome (`chrome --headless --screenshot`). Capture at 375/768/1280 × themes: force ID26 dark by adding `theme-dark theme-id26-dark` class via URL hash shim or `--virtual-time`… simplest: temporary query-param script in a *copy* of dist (never commit test shim into source). Views: search (initial), search results, filters open, detail, compare.
- [ ] **Step 2: Compare** each screenshot against spec §9/§13 rows: button states, badge heights, canvas `#000000` in dark (Review Focus #1), no 375px overflow (#4), contrast spot-checks (text-primary on canvas ≥4.5 — compute from token hexes in JSON, no eyeballing).
- [ ] **Step 3: Keyboard/focus pass:** tab order through search → filters → card buttons; `:focus-visible` ring visible in screenshot (capture one focused state); clear-button focus behaviour (#5).
- [ ] **Step 4: Fix discrepancies found, rebuild, re-screenshot affected views.**
- [ ] **Step 5: Run `ux-audit`** skill; apply blocking fixes only.
- [ ] **Step 6: Final gates:** `npm run build`, `tsc --noEmit`, `python -m pytest -q` — report results verbatim. No commit (user rule).

---

## Self-review notes

- Spec coverage: §3 themes→Task 1; §4/§5 tokens→Task 1 (artifact JSON is source); §7 typography→Tasks 1+3; §8 spacing/sizing→Tasks 1–2; §9 components→Tasks 2–4; §10 responsive→Task 6; §11 a11y→Tasks 3,4,6; §12 mapping→Tasks 2–4; §13 discrepancies→Tasks 1–4; §14 gaps→sizing resolved from artifact (`--cds-sizing-*` present — better than expected; Dialog remains out of scope per spec).
- No placeholders: every step has commands/expected output. One deliberate unknown is Task 6 Step 1 tooling (no Playwright in repo) — ordered fallbacks given, flagged as limitation in final report if headless capture unavailable.
- Type consistency: CSS var names come only from `cds-id26-tokens.json` keys + bridge names listed in Task 1 — Tasks 2–4 must not invent new ones.
