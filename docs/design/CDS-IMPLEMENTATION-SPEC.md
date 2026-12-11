# CDS Implementation Specification — Coop MCP Recipe Viewer

Evidence-based specification for aligning the MCP Apps recipe viewer
(`src/coop_mcp/ui/`, resource `ui://coop/recipe-viewer`) with the Coop
Design System (CDS), ID26 theme. Status: **draft for review** — written
before any implementation changes, per the investigation-first brief.

Every claim below is tagged with its evidence class:

- **[docs]** — verified on designsystem.coop.se.
- **[storybook]** — verified in Storybook's rendered CSS bundle
  (`iframe-mvlhKJxQ.css`, build `68cd5dff6d870d05439408b0`).
- **[inferred]** — derived locally; derivation stated, official value
  not publicly established.
- **[not verified]** — could not be established from available sources.

---

## 1. Sources inspected

| Source | URL / path | Used for |
|---|---|---|
| CDS docs index | `https://designsystem.coop.se/llms.txt` | Page discovery |
| Web apps setup | `/docs/getting-started/for-developers/web` | Registry, packages, theme classes, imports **[docs]** |
| Tokens | `/docs/foundation/tokens` | 3-layer architecture, naming **[docs]** |
| Colour | `/docs/foundation/colour` | Classic light/dark semantic tables **[docs]** |
| Typography | `/docs/foundation/typography` | Semantic style families, no numeric values **[docs]** |
| Spacing | `/docs/foundation/spacing` | Spacing/radius/width/sizing token names, 4px base **[docs]** |
| Iconography | `/docs/foundation/iconography` | Sizes/stroke scaling, 24px grid **[docs]** |
| Accessibility (developer) | `/docs/foundation/accessibility/developer-checklist` | Focus, labels, states **[docs]** |
| Button, Card, Search Field, Badge, Select Field, Tag, Toggle Button, Image | `/docs/components/<name>` | Variants, states, sizes **[docs]** |
| CDS Storybook | `https://master--68cd5dff6d870d05439408b0.chromatic.com/` | `index.json` story inventory; `assets/iframe-mvlhKJxQ.css` token mining **[storybook]** |
| cds-code skill refs | `~/.claude/skills/cds-code/references/foundations/{Tokens,Fonts}.md`, `components/{Button,Icon}.md` | Import layering, ID26 icon syntax, data-cds marker **[docs]** |
| Current app | `src/coop_mcp/ui/src/{mcp-app.tsx,coop-theme.css,widgets/RecipeViewer.tsx,components/ui/*}` | Phase 2 inspection |

**Package access check:** `npm view @coop/cds-tokens` on the public
registry returns 404. Official packages ship from Coop's private Azure
feed (`pkgs.dev.azure.com/coopse/9e30c06b-…/_packaging/CDS_feed@Release`)
and require a Coop PAT plus React ≥19.1 **[docs]**. The app runs React
18.2. **Decision (approved): local faithful reproduction** — official
token names/values reproduced locally, no fake `@coop/*` imports.

## 2. Version / build identifiers

- Storybook build: `68cd5dff6d870d05439408b0` (Chromatic master branch)
  **[storybook]**.
- Package versions pinned in docs examples: `@coop/cds-components ~4.3.0`,
  `@coop/cds-tokens ~3.1.0` **[docs]** — informational only; packages are
  not installed.
- App: `coop-mcp-ui@1.0.0`, Vite 5 + `vite-plugin-singlefile`, Tailwind 4,
  `@openai/apps-sdk-ui@0.1.0`, `@modelcontextprotocol/ext-apps@2.0.4`.

## 3. Theme architecture

CDS theming = setting a class on `<html>`; all themes share the same
`--cds-*` token names, only values change **[docs]**. Import layering
(base first, then overrides) **[docs]**:

| Theme | `<html>` classes | Token sheets (in order) | Fonts |
|---|---|---|---|
| Classic light | *(none)* | `variables.light.css` | `fonts.css` |
| Classic dark | `theme-dark` | `variables.light.css`, `experimental/variables.dark.css` | `fonts.css` |
| **ID26 light** | `theme-id26-light` | `variables.light.css`, `experimental/variables.id26-light.css` | `experimental/fonts.css` |
| **ID26 dark** | `theme-dark theme-id26-dark` | `variables.light.css`, `experimental/variables.dark.css`, `experimental/variables.id26-dark.css` | `experimental/fonts.css` |

Storybook's rendered CSS confirms exactly this layering: `:root` base
(383 tokens), `html.theme-dark, html.theme-id26-dark` (383), ID26 light
overrides (176), ID26 dark overrides (179) **[storybook]**.

The viewer's target is **ID26** in both modes. Host theme arrives via
`onhostcontextchanged` in `mcp-app.tsx:66-83`, which already toggles
`theme-id26-light` / `theme-dark theme-id26-dark` plus the SDK's
`[data-theme]` — correct, unchanged by this work.

**Critical discrepancy found:** ID26 dark values differ materially from
classic dark **[storybook]** — e.g. canvas `#000000` (classic dark
`#1A1714`), brand-primary `#0a893d` (classic `#008A14`), elevated
`#1a1a1a`. The current `coop-theme.css` uses classic pairs as ID26
stand-ins (admitted at `coop-theme.css:310-316`). The implementation
must resolve the full ID26 stacks from the mined Storybook CSS, not
copy classic values.

## 4. Primitive token inventory

Primitives are raw values; product code must not apply them directly
**[docs]**. In the local reproduction they exist only as the base layer
feeding semantic tokens.

- **Colour primitives:** the resolved hex/rgba values per theme
  **[storybook]**. (Primitive *names*, e.g. `color.blue.600`, are not
  published for consumer use **[docs]**.)
- **Spacing scale [storybook]:** `3xsm 2px · 2xsm 4px · xsm 8px · sm 12px ·
  md 16px · lg 24px · xlg 40px · 2xlg 48px · 3xlg 56px · 4xlg 64px ·
  none 0px · px 1px` — every value a multiple of the 4px base **[docs]**.
  Token names: `--cds-spacing-*`.
- **Border radius [storybook]:** `none 0 · 2xsm 4px · xsm 8px · sm 12px ·
  md 16px · lg 24px · xlg 40px · full 9999999px` — `--cds-border-radius-*`.
- **Border width [storybook]:** `default 1px · divider 1px · focus 2px ·
  strong 2px` — `--cds-border-width-*`.
- **Sizing:** token names published (`sizing.3xsmall` … `sizing.4xlarge`,
  `utility.touch-target-min`) but **no numeric values** **[docs]**.
  Field heights are the exception: medium 40px, large 48px **[docs]**.
  Remaining sizing values: **[inferred]** where needed, or omitted.
- **Shadows:** no shadow tokens published **[docs]**; none found in the
  mined `--cds-*` set **[storybook]**. The viewer's invented
  `--shadow-sm/md/lg/xl` are therefore non-CDS and will be removed or
  replaced with border-only elevation (§9).

## 5. Semantic token inventory

### 5.1 Colour — classic (base) values **[docs]**

Full light/dark tables were retrieved from the colour page (background,
icon, interaction-state, interactive, stroke, text families). The
values the viewer actually consumes, light / dark:

| Token (`--cds-semantic-color-…`) | Light | Dark |
|---|---|---|
| `background-canvas` | `#FBF8F4` | `#1A1714` |
| `background-elevated` | `#FFFFFF` | `#26221D` |
| `background-sheet` | `#FFFFFF` | `#26221D` |
| `background-subtle` | `#EFE9E1` | `#3A332C` |
| `background-strong` | `#E2D8CA` | `#4B4339` |
| `background-inverse` | `#3A332C` | `#FBF8F4` |
| `background-brand-primary` | `#008A14` | `#008A14` |
| `background-brand-accent` | `#8EF54F` | `#8EF54F` |
| `background-brand-secondary` | `#003D09` | `#005E0E` |
| `background-brand-tertiary` | `#CCE8D0` | `#003307` |
| `text-primary` | `#26221D` | `#FFFFFF` |
| `text-secondary` | `#5C5347` | `#E2D8CA` |
| `text-tertiary` | `#003D09` | `#FFFFFF` |
| `text-highlight` | `#007411` | `#52AF60` |
| `icon-primary` / `icon-secondary` / `icon-highlight` | `#26221D` / `#5C5347` / `#008A14` | `#FFFFFF` / `#E2D8CA` / `#52AF60` |
| `stroke-divider` / `stroke-subtle` / `stroke-strong` / `stroke-highlight` | `#00000033` / `#0000001A` / `#D7C9B8` / `#008A14` | `#FFFFFF33` / `#FFFFFF26` / `#A5947F` / `#52AF60` |
| `interactive-primary-background/-text` | `#008A14` / `#FFFFFF` | same |
| `interactive-secondary-background/-text` | `#A3D5AB` / `#004D0B` | `#7AC285` / `#003307` |
| `interactive-subtle-background/-stroke` | `#FBF8F4` / `#E2D8CA` | `#3A332C` / `#5C5347` |
| `interactive-outlined-stroke/-text` | `#3A332C` | `#D7C9B8` |
| `interactive-control-background/-stroke/-text` | `#FFFFFF` / `#00000080` / `#26221D` | `#5C5347` / `#FFFFFF80` / `#FFFFFF` |
| `interactive-card-background/-text` | `#FFFFFF` / `#005E0E` | `#26221D` / `#FFFFFF` |
| `text-feedback-error` | `#CC0000` | `#EB8E8E` |

Interaction states are overlays above the unchanged rest fill:
`hover #0000001A`, `pressed #00000033`, `dragged #0000004D` (light) —
per-variant `-hover`/`-pressed` background tokens equal the rest fill,
so state change comes from the overlay, not a new fill **[docs]**.
Current `coop-theme.css` instead invents hover hexes (`#007a11`,
`#006a0f`) — to be replaced.

### 5.2 Colour — ID26 resolved stacks **[storybook — verified 2026-12-10]**

Resolved from the mined bundle (1121 declarations): `:root` base
(383 tokens) → classic-dark layer → ID26 overrides (light 176 decls,
dark 179 decls), giving 383 tokens per theme. Key resolved ID26
values (full machine-readable set:
`docs/design/tokens/cds-id26-tokens.json`):

| Token | ID26 light | ID26 dark |
|---|---|---|
| `background-canvas` | `#fbf8f4` | `#000000` |
| `background-elevated` | `#ffffff` | `#26221d` |
| `background-subtle` | `#efe9e1` | `#3a332c` |
| `background-strong` | `#e2d8ca` | `#5c5347` |
| `background-inverse` | `#3a332c` | `#fbf8f4` |
| `background-brand-primary` | `#008a14` | `#008a14` |
| `background-brand-accent` | `#8ef54f` | `#8ef54f` |
| `background-brand-secondary` | `#003d09` | `#005e0e` |
| `background-brand-tertiary` | `#cce8d0` | `#a3d5ab` |
| `text-primary` | `#26221d` | `#ffffff` |
| `text-secondary` | `#5c5347` | `#e2d8ca` |
| `text-tertiary` | `#003d09` | `#ffffff` |
| `text-highlight` | `#008a14` | `#52af60` |
| `stroke-strong` | `#d7c9b8` | `#a5947f` |
| `stroke-highlight` | `#008a14` | `#52af60` |
| `interactive-primary-background` | `#008a14` | `#008a14` |
| `interactive-secondary-background` | `#a3d5ab` | `#7ac285` |
| `interactive-secondary-text` | `#004d0b` | `#003307` |
| `interactive-outlined-stroke` | `#3a332c` | `#d7c9b8` |
| `interactive-control-background` | `#ffffff` | `#5c5347` |
| `interactive-control-stroke` | `#857867` | `#e2d8ca` |
| `interactive-card-text` | `#005e0e` | `#ffffff` |
| `text-feedback-error` | `#cc0000` | `#eb8e8e` |

**Correction to earlier draft:** the Storybook `:root` base is a cooler
palette (`canvas #f5f5f5`, `brand-primary #0a893d`) that differs from
the docs' classic tables; ID26 layers restore the warm Coop palette
over it. ID26 differs from classic in 125 (light) / 133 (dark) tokens
**[storybook]**. ID26-light matches the docs' classic-light table for
most background/brand/text tokens, with real deltas e.g.
`text-highlight #008a14` (docs `#007411`) and
`interactive-control-stroke #857867` (docs `#00000080`). The local
implementation emits the ID26 stacks above; where the viewer needs a
token not in this subset, it reads the full JSON artifact — it never
falls back to classic docs values silently.

### 5.3 Typography **[docs + storybook]**

Docs publish families only (display/header/intro/accent/body/body-link/
pricing; weights regular/bold/black) with **no numeric values**. The
Storybook CSS bundle supplies them per theme **[storybook — verified
2026-12-10]**. ID26 findings:

- **Sizes and line-heights are identical to classic** for every family
  (e.g. body md `1rem/1.3rem`, header lg `1.5rem/1.8rem`, display xlg
  `3.75rem/3.75rem`). Full resolved ID26 typography set is in
  `docs/design/tokens/cds-id26-tokens.json`.
- **Families swap:** body/body-link/header/intro `AkkuratStd` →
  `Coop Sans Variable`; display/pricing `Coop New` →
  `Coop Sans Variable`; accent `Coop New` → `Coop Marker`, rotation
  `0deg` → `8deg`, accent weight `800` → `400`.
- **Weights rise:** bold `600` → `700` (body/header), display black
  `800` → `900`, pricing bold `800` → `900`.
- Letter-spacing is `0px` for every style in both themes.

ID26's interface face is **Coop Sans Variable** (registered by
`@coop/cds-fonts/experimental/fonts.css`, bundled locally as
`CoopSansVariableVF.woff2`) **[docs + storybook]**. The viewer's
invented scale (`coop-theme.css:138-146`) was wrong in weights and
families, not sizes; it is replaced by the mined tokens. Watch-out:
ID26's `header` bold (700) and display bold (700) are the correct
heading weights — the project's earlier "no weight >600" note in
`Text.tsx:35` conflicts with ID26 and is superseded by this spec.

Rules: use `--cds-semantic-typography-<family>-font-family|-font-size-*|
-font-weight-*|-line-height-*|-letter-spacing` — never hardcode the font
name in component styles **[docs]**. No Arial/Inter/Roboto/system fonts
as the intended face.

### 5.4 Spacing / radius / width

Semantic use of the §4 scales by role (page-edge insets: `spacing.medium`
mobile, `spacing.large`/`xlarge` tablet+ **[docs]**; tight metadata gaps:
`spacing.3xsmall` **[docs]**).

## 6. Component token inventory

CDS component tokens are scoped to one element (e.g.
`button.background.primary`) and used only where semantic coverage is
insufficient **[docs]**. Locally, component-level rules in
`.recipe-viewer` reference semantic tokens per state (§5.1 overlay
model). No separate `--cds-component-*` namespace is published for
consumers **[not verified]** — component values are composed from
semantic tokens + sizing in styles.

## 7. Typography specification (viewer mapping)

| Viewer element | CDS semantic style | Evidence |
|---|---|---|
| Recipe title (detail) | `display-*` (bold/black per docs inventory) | **[docs]** family; size from **[storybook]** |
| Section headings (Ingredienser, Instruktioner) | `header-*` | **[docs] + [storybook]** |
| Description/intro | `intro-*` | **[docs]** |
| Body, ingredients, instructions | `body-*` | **[docs] + [storybook]** |
| Links ("Visa på Coop.se") | `body-link-*` | **[docs]** |
| Badges/metadata | `body-sm` at badge height 23/27px | **[docs]** sizes; **[storybook]** type |
| Button labels | `body-*` bold (per Button anatomy) | **[docs]** |

## 8. Spacing and sizing rules

- 4px base scale (§4); page padding `spacing.medium` → `spacing.large`
  at ≥tablet **[docs]**.
- Field heights: medium 40px, large 48px, uniform within a form **[docs]**.
- Button sizes: small / default / large (+4xLarge unused here); 8px gap
  between grouped buttons **[docs]**.
- Badge: small 23px, medium (default) 27px high **[docs]**.
- Touch targets ≥44px per project profile (`.ux-profile.md`); CDS
  minimum pointer size 24×24 (§10) — project rule is stricter and wins
  for touch **[inferred — project standard, not CDS]**.
- Image ratios: cards 4:3, hero 16:9 **[docs]** (already correct).

## 9. Component variants and states

**Button** — themes: primary, secondary, subtle, outlined, inverse,
outlined-subtle, critical, destructive **[docs]**. Viewer uses primary /
secondary / subtle / outlined. States: default, hover (overlay),
pressed (overlay), loading (pending; blocks re-press, remains
focusable **[docs]**), disabled (exposed to AT; explain why **[docs]**).
SDK mapping (existing, verified against docs): `solid+primary` →
primary, `soft+secondary` → secondary, `ghost+secondary` → subtle,
`outline` → outlined.

**SearchField** — visible label = accessible name (placeholder is not a
label); 40px medium / 48px large; clear button appears with a value,
keeps focus, Escape clears; results-count announced **[docs]**. Current
viewer: bare `Input` with `aria-label` only — non-compliant.

**SelectField** — 40/48px; Escape/outside closes, focus returns to
trigger; read-only stays focusable, disabled leaves tab order **[docs]**.

**Badge** — read-only status/category/count; pill; themes neutral,
inverse, green, red, orange, blue, purple × subtle **[docs]**. Selectable
items are **Tag**, not Badge **[docs]** — viewer categories/difficulty/
time are Badges (correct); the compare toggle is a button with
`aria-pressed` (correct semantics, restyle to ToggleButton appearance).

**Card** — stroked shell default, medium radius + medium padding
default, image edge-to-edge; clickable card must be keyboard-reachable;
no interactive children inside a clickable card **[docs]**. Viewer cards
contain buttons, so the card itself stays static (correct) — title
actions carry the interaction.

**Icons** — CDS sizes 16/24/40/64px with stroke 1.25/2/2.5/3.5px,
24px grid, `currentColor`, sized via the icon API never CSS **[docs]**.
Official glyphs (`@coop/cds-icons/id26`) unavailable; SDK glyphs are
rendered at CDS sizes with decorative ones `aria-hidden`. Glyph shapes:
**[not verified]** against ID26 set.

**Notification** — variants critical / warning / success / neutral;
placed at the start of the section it describes, fills its column
width; no built-in close or action; critical/warning announced urgently,
success/neutral politely **[docs]**. The viewer's top-of-page SDK
`Alert` (red) maps to Notification critical; error text must never
blame the user and must offer recovery (tone rules, §11).

**NumberField** — visible label = accessible name; unit/prefix/suffix
decorative; steppers named ("Minska portioner"/"Öka portioner"),
arrow keys step, boundary disables the stepper (viewer: min 1, max
50 — matches existing `handleScale` guards); validation on blur/submit,
never while typing; 40px medium / 48px large **[docs]**. The viewer
portion stepper (`RecipeViewer.tsx:1003-1045`) already implements the
behaviour; restyle to 40px + tokens and keep the named steppers.

**Skeleton, Table, Dialog:** Skeleton keeps SDK rendering restyled to
tokens; Table gets `scope="col"` headers. Dialog docs not fetched —
viewer has no dialog; marked **[not verified]**, out of scope unless a
modal is introduced.

## 10. Responsive behaviour

- Page-edge inset grows at tablet/desktop (`spacing.large`/`xlarge`)
  **[docs]**; grid collapses to one column at 375px (verify per Phase 5).
- `.ux-profile.md` + `viewports` skill: usable 375→1280px, no page
  overflow, 44px targets. Existing breakpoints (`sm/md/lg` grids,
  `max-width:640px` rules) retained unless screenshots show violations.

## 11. Accessibility requirements

From CDS developer checklist **[docs]** + project profile (WCAG 2.1 AA):
visible `:focus-visible` (CDS `border.width.focus` = 2px), keyboard
reachability preserved, reading/focus order matches task, visible labels
on every field, validation tied to its field, disabled/error exposed to
AT (not visual only), no colour-alone meaning, changes outside focus
announced (live region for result counts), larger-system-text tested,
contrast ≥4.5:1 normal / 3:1 large (project standard; CDS states the
principle without ratios **[docs]**).

## 12. Mapping: CDS → recipe viewer

| CDS component | Viewer usage | File |
|---|---|---|
| Button (primary/secondary/subtle/outlined) | Sök, Visa filter, Jämför, Visa recept, Rensa filter | `RecipeViewer.tsx` + `.Button` rules |
| IconButton | Portion stepper −/+ (needs accessible name — present) | `RecipeViewer.tsx:1010-1028` |
| SearchField | Main recipe search (40/48px, label, clear, Escape) | `RecipeViewer.tsx:638-650` |
| SelectField | Kategori, Måltidstyp, Svårighetsgrad, Min betyg, Kostpreferens, Sortera | `RecipeViewer.tsx:686-758` |
| TextField / NumberField | Max tid; portion count input | `RecipeViewer.tsx:713-719, 1013-1025` |
| Badge | Time, difficulty, servings, categories, rating | `RecipeViewer.tsx` (multiple) |
| ToggleButton semantics | Jämför/Vald toggle (`aria-pressed` — keep) | `RecipeViewer.tsx:868-876` |
| Card | Recipe cards, compare cards, filter panel | `components/ui/Card.tsx` |
| Image (4:3 / 16:9) | Card + hero images, branded placeholder | `RecipeViewer.tsx:236-247` |
| Table | Comparison table | `components/ui/Table.tsx` |
| Skeleton | Loading states | `components/ui/Skeleton.tsx` |
| Notification (Alert) | Error banner | `RecipeViewer.tsx:1240-1244` |

## 13. Discrepancy report (Phase 2 output)

| Area | Current implementation | Official CDS reference | Required correction |
|---|---|---|---|
| ID26 dark values | Classic dark pairs reused as ID26 (`coop-theme.css:310-316`) | ID26 stacks differ (canvas `#000`, brand `#0a893d`) **[storybook]** | Resolve mined ID26 sheets |
| Category themes | Invented `--color-primary` per category + 4px left borders (`coop-theme.css:234-308`) | No such CDS pattern; Badge/Cards use semantic tokens **[docs]** | Delete; use neutral Badge |
| Button hover/pressed | Invented `#007a11/#006a0f` | Interaction-state overlays `#0000001A/#00000033` **[docs]** | Overlay model |
| Search field | Bare Input, `aria-label` only, no clear/Escape | SearchField: visible label, clear, Escape, 48px large **[docs]** | Rebuild as labelled field |
| Badge heights | Unpinned (SDK defaults + overrides) | 23px sm / 27px md **[docs]** | Pin heights |
| Typography sizes | Invented rem scale (`coop-theme.css:138-146`) | `--cds-semantic-typography-*` values **[storybook]** | Replace with mined tokens |
| Shadows | Invented `--shadow-*` | No CDS shadow tokens **[docs]** | Remove; borders carry elevation |
| Icons | SDK glyphs at arbitrary sizes, some not `aria-hidden` | 16/24px + stroke scaling, decorative hidden **[docs]** | CDS sizes; hide decorative |
| Card padding | Hardcoded `px-6 py-4` in `Card.tsx:18,45` | Medium padding default **[docs]** | Token-driven padding |
| Field heights | Mixed 40px rule + SDK sizes | 40px medium / 48px large uniform **[docs]** | Unify |
| Alias sprawl | `--coop-*`, `--color-*`, `--cds-semantic-*`, SDK tokens (4 layers) | 3 layers: primitive→semantic→component **[docs]** | Collapse to CDS layers + thin SDK bridge |

## 14. Known gaps and inferred values

1. ~~**ID26-light delta list**~~ — **closed 2026-12-10:** full ID26
   light/dark stacks resolved from Storybook CSS into
   `docs/design/tokens/cds-id26-tokens.json` (383 tokens/theme;
   125 light / 133 dark deltas vs classic) **[storybook]**. §5.2
   reflects the resolved values; an earlier draft's ID26-dark examples
   were corrected (brand-primary `#008a14`, not the base `#0a893d`).
2. **Sizing numeric values** beyond field heights (button heights per
   size, icon-button sizes): not published **[docs]**; mined from
   Storybook component_css during implementation where possible, else
   **[inferred]** from rendered Storybook measurements.
3. ~~**Notification / Number Field docs**~~ — **closed 2026-12-10:**
   fetched and folded into §9. Dialog docs remain **[not verified]**
   and out of scope (viewer has no modal).
4. **Official components/tokens packages:** uninstallable without a
   Coop PAT (private feed) **[docs]** — reproduction is faithful to
   published/mined values, not package source. `data-cds` markers
   (cds-code) therefore absent — expected, not faked.
5. **Icon glyph fidelity:** ID26 glyph shapes **[not verified]**; SDK
   glyphs at CDS sizes/weights are the documented fallback.
6. **Current viewer typography px values** (e.g. `--font-size-*` scale)
   are **[inferred]** until replaced by mined `--cds-semantic-typography-*`
   values; the spec's §7 mapping is the target state.
7. **Storybook interactive-state inspection** (live hover/focus in a
   browser) not performed during investigation; Phase 5 screenshot
   comparison covers rendered states achievable headlessly.

---

## 15. Verification addendum (2026-12-10)

Spec re-verified before planning, per user request. Corrections applied
above: §5.2 ID26 colour stacks resolved from mined Storybook CSS
(earlier ID26-dark brand examples were wrong — base-layer values, not
ID26); §5.3 typography fully resolved (ID26 = classic sizes, Coop Sans
Variable families, bold 700/black 900); §9 Notification/NumberField
docs fetched; §14 items 1 and 3 closed. Machine-readable token
artifact: `docs/design/tokens/cds-id26-tokens.json` (supersedes the
docs' classic tables wherever they conflict for ID26).

*Next step after approval: implementation plan (writing-plans), then
Phase 4 implementation and Phase 5 visual verification. No commits.*
