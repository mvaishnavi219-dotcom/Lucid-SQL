# Lucid SQL — Design Tokens & Component Specification

Extracted directly from `design_reference/` (source of truth for all visual tokens, typography, spacing, motion, copy, and component structures).

---

## 1. Color Palette & CSS Custom Properties (`:root` / `[data-theme="dark"]`)

### Surfaces & Backgrounds
| Token | Value | Usage |
|---|---|---|
| `--bg-base` | `#0B1020` | Page canvas, code block background, segmented toggle inner track |
| `--bg-surface` | `#121A2E` | Primary cards, sidebar, inputs, modals, toast container |
| `--bg-elevated` | `#1A2440` | Secondary buttons, active toggle pills, icon containers, badges |
| `--bg-glass` | `rgba(18, 26, 46, 0.78)` | Sticky glassmorphic chat composer (`backdrop-filter: blur(18px)`) |
| `--bg-subtle` | `rgba(26, 36, 64, 0.45)` | Nested definition blocks, code block headers, dashed empty containers |

### Borders
| Token | Value | Usage |
|---|---|---|
| `--border-subtle` | `rgba(38, 50, 79, 0.65)` | Cards, sidebar dividers, table row dividers, header bars |
| `--border-default` | `rgba(38, 50, 79, 0.95)` | Inputs, code blocks, secondary buttons, modals |
| `--border-strong` | `rgba(56, 74, 115, 0.95)` | Scrollbar hover, checkbox/radio borders, baseline hairline |
| `--border-dashed` | `rgba(56, 74, 115, 0.7)` | Dashed empty-state blocks and chart placeholders |

### Brand Accents (used sparingly: logo, primary buttons, active states, focus glow)
| Token | Value | Usage |
|---|---|---|
| `--accent-cyan` | `#22D3EE` | Primary gradient start, active icons, pipeline active indicator |
| `--accent-blue` | `#3B82F6` | Primary gradient end |
| Brand gradient | `linear-gradient(135deg, #22D3EE 0%, #3B82F6 100%)` | Logo mark, primary buttons, active sidebar indicator, tab underline |
| `--accent-cyan-soft` | `rgba(34, 211, 238, 0.12)` | Active nav pill bg, active chip bg, Semantic compare column header |
| `--accent-cyan-border` | `rgba(34, 211, 238, 0.34)` | Focus borders, active chips, card hover border, active pipeline step |
| `--accent-glow` | `rgba(34, 211, 238, 0.18)` | Hero logo ambient glow |

### Semantic Status Colors
| State | Text / Icon | Background | Border | Usage |
|---|---|---|---|---|
| **Success / Validated** | `#34D399` | `rgba(52, 211, 153, 0.12)` | `rgba(52, 211, 153, 0.30)` | Validated SQL badge, backend healthy dot, verified steps |
| **Ambiguity / Amber** | `#F59E0B` | `rgba(245, 158, 11, 0.11)` | `rgba(245, 158, 11, 0.34)` | **ONLY** for Clarification cards & ambiguity warnings |
| **Error** | `#F87171` | `rgba(248, 113, 113, 0.12)` | `rgba(248, 113, 113, 0.32)` | Validation errors, backend errors, failed baseline consistency |

### Text Hierarchy
| Token | Value | Usage |
|---|---|---|
| `--text-primary` | `#E6EAF2` | Headings, primary labels, active tabs, KPI values |
| `--text-secondary` | `#94A3B8` | Subtitles, descriptions, inactive nav items, table text |
| `--text-muted` | `#64748B` | Captions, section labels, placeholders, line numbers |

### Textures & Shadows
- **Grid line**: `--grid-line: rgba(38, 50, 79, 0.28)`
  - Architectural line grid (`.lucid-grid-bg`): `32px × 32px` 1px grid lines with top-down fade mask (`linear-gradient(to bottom, black 25%, transparent 100%)`).
  - Dot grid (`.lucid-dot-grid`): `radial-gradient(var(--grid-line) 1.25px, transparent 1.25px)` at `24px × 24px` for Join Graph canvas.
- **Skeleton**: `--skeleton-base: rgba(38, 50, 79, 0.42)`, `--skeleton-shine: rgba(148, 163, 184, 0.16)`
- **Card shadow**: `0 1px 2px rgba(0, 0, 0, 0.35), 0 8px 24px -12px rgba(0, 0, 0, 0.45)`
- **Card hover shadow**: `0 12px 30px -12px rgba(2, 6, 23, 0.7), 0 0 0 1px rgba(34, 211, 238, 0.22)`
- **Focus shadow**: `0 0 0 3px rgba(34, 211, 238, 0.16), 0 0 24px -6px rgba(34, 211, 238, 0.28)`
- **Composer shadow**: `0 16px 40px -14px rgba(2, 6, 23, 0.72), 0 0 0 1px rgba(38, 50, 79, 0.8)`
- **Primary button shadow**: `0 6px 20px -6px rgba(34, 211, 238, 0.45)` (hover: `0 10px 28px -6px rgba(34, 211, 238, 0.6)`)

---

## 2. Typography & Font Stacks

- **UI Sans**: `'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif` (weights: 400, 500, 600, 700)
- **Code / SQL / Metrics / Monospace**: `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` (weights: 400, 500, 600)
- **Google Fonts URL**: `https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap`

### Scale
| Role | Size | Weight | Tracking | Line Height |
|---|---|---|---|---|
| Hero H1 (`AskPage`) | `32px` / `42px` (desktop) | `600` | `-0.03em` | `1.12` |
| Page H1 (`Semantic`, `Compare`, `Eval`) | `32px` | `600` | `-0.025em` | `1.2` |
| KPI Value | `32px` (monospace) | `600` | `-0.03em` | `1.0` |
| Section H2 | `18px–20px` | `600` | `-0.015em` to `-0.02em` | `1.3` |
| Card Title / Clarification H3 | `16px–18px` | `600` | `-0.015em` | `1.35` |
| Body / Chat Input | `15px` | `400` | `normal` | `1.55` |
| Secondary / Nav / Tab | `14px` | `500` | `normal` | `1.4` |
| SQL Code | `13px` (mono) | `400` | `normal` | `24px` (`1.85`) |
| Badges / Captions | `12px` | `500` | `0.01em` | `1.4` |
| Micro / Section Eyebrow | `11px` uppercase | `500` | `0.06em–0.08em` | `1.2` |

---

## 3. Spacing, Radii & Layout Grid

- **Base unit**: `8px` grid (`4px`, `8px`, `12px`, `16px`, `20px`, `24px`, `32px`).
- **Max widths**:
  - `Ask` page content: `960px` centered (`820px` composer width)
  - `Semantic Layer`, `Compare`, `Evaluation` pages: `1200px` centered
- **Sidebar**: `252px` expanded (`72px` collapsed), sticky full-height, `1px solid var(--border-subtle)` right border, `--bg-surface` background.
- **Border Radii**:
  - Cards / Modals / Chat Composer / EmptyState: `16px`
  - CodeBlock / Clarification Option Cards / Inner Chart Frame: `14px`
  - Inputs / Buttons (md/lg) / Nav Items / Result Table Frame: `12px`
  - Icon badges / Small buttons (`sm`) / Search toggle: `10px`
  - Hero LogoMark frame: `20px`
  - Pills / Chips / Badges / Scrollbars: `9999px` (`rounded-full`)

---

## 4. Motion & Animation Timings

- **Primary easing curve**: `cubic-bezier(0.22, 1, 0.36, 1)` (smooth deceleration)
- **Card hover lift**: `transform: translateY(-2px)`, `220ms cubic-bezier(0.22, 1, 0.36, 1)`, cyan border + `--shadow-card-hover`
- **Button hover**: `scale(1.02)` (`active: scale(0.99)`), `200ms`
- **Page entrance (`.lucid-page-enter`)**: `opacity: 0 -> 1`, `translateY(12px -> 0)`, `350ms`
- **Staggered reveal (`.lucid-reveal`)**: `420ms`, `60ms` stagger per item
- **SQL line reveal (`.lucid-sql-line`)**: `opacity: 0 -> 1`, `translateX(-6px -> 0)`, `280ms`, `70ms` per line
- **Shimmer skeleton**: `2.4s cubic-bezier(0.4, 0, 0.2, 1) infinite`, diagonal `115deg`
- **Pipeline active pulse**: `1.8s infinite` cyan ring (`rgba(34, 211, 238, 0.45)`)
- **Intro Splash (`IntroSplash.tsx`)**:
  - Total duration: ~`3.55s`
  - `0.0s–1.0s`: `36px` grid fades in with radial mask (`850ms`), 7 scattered nodes fade in (`520ms`, `65ms` stagger)
  - `1.0s–2.2s`: Nodes move to organized hexagon+hub positions (`760ms`), 9 cyan-to-blue gradient edges draw via `stroke-dashoffset` (`780ms`, `55ms` stagger)
  - `2.2s–3.0s`: Graph scales down (`0.32`) and fades out (`420ms`), `LogoMark` (`48px` with glow) appears, `"Lucid SQL"` types in (`52ms/char`), tagline `"Ask in plain English. Get answers you can trust."` fades up (`380ms`)
  - `3.0s–3.55s`: Splash fades out (`500ms`), app scales `0.98 -> 1.0`
  - Skip button bottom-right (`Skip`), `Escape` key to skip, `prefers-reduced-motion: reduce` immediate bypass.

---

## 5. Component Specifications & Copy Text

### Logo (`Logo.tsx`)
- Precision outer hexagon + inner semantic lattice + center verified node (`#22D3EE` → `#3B82F6`), `viewBox="0 0 40 40"`.
- Wordmark: `Lucid ` (`#E6EAF2`) + `SQL` (`.lucid-gradient-text`), `font-semibold`, `tracking-[-0.025em]`.

### Sidebar (`Sidebar.tsx`)
- Header: Logo (`30px` mark)
- Section `"WORKSPACE"`: `Ask`, `Semantic Layer`, `Compare`, `Evaluation`
- Bottom panel:
  - Model selector card (`Model` + `OpenAI` | `Gemini` segmented control)
  - Backend health indicator dot (`#34D399` healthy / `#F87171` unreachable)
  - Replay intro button

### Ask Page (`AskPage.tsx`, `PipelineProgress.tsx`, `ClarificationCard.tsx`, `AnswerCard.tsx`)
- Top status bar: green dot + `Governed semantic compiler · {model}`
- Hero heading: `"What would you like to know?"`
- Hero subtitle: `"Answers are built strictly from governed definitions in your semantic layer. Ambiguous terms trigger a clarification before deterministic SQL is compiled and validated."`
- Example chips: outlined pills with sparkle icon
- Chat composer placeholder: `"Ask a question in plain English..."`
- 5-step pipeline (`PipelineProgress`): `Understanding` → `Mapping` → `Compiling` → `Validating` → `Running` (subtitle: `Deterministic compilation pipeline`)
- Clarification Card (`ClarificationCard`):
  - `3px` left border `#F59E0B` + subtle left-to-right amber gradient wash
  - Heading: `"This could mean a few things"`
  - Subtitle: `"Choose the governed definition you intend so compilation stays exact."`
  - Badge: `Clarification needed` (amber)
  - Selectable option cards with radio circle, `kind` tag (`Metric` / `Dimension`), description
  - Checkbox: `"Remember my choice"`
  - Primary CTA: `"Continue with selection"`
- Answer Card (`AnswerCard`):
  - Header: `Result` + `Validated` emerald badge + right meta `Semantic Layer · Deterministic`
  - Tabs: `Result Table` | `Chart` | `SQL` | `Definition`
  - `Definition` tab heading: `"How this was calculated"` (`Governed lineage`), 4 cards: `Metric`, `Dimension`, `Join Path`, `Filters`

### Semantic Layer Page (`SemanticLayerPage.tsx`)
- Title: `"Semantic Layer"`
- Subtitle: `"Inspect governed metrics, dimensions, verified joins, and vocabulary synonyms."`
- Search input placeholder: `"Search definitions..."`
- Tabs: `Metrics` | `Dimensions` | `Joins` | `Synonyms` (with counts)
- Definition cards: Kind eyebrow, Name, Description, Formula monospace frame (`#0B1020`), Synonyms tags footer
- Join Graph section: `"Entity Join Graph"` — `"Visual topology of verified tables and join keys in your semantic layer."` on dot-grid canvas

### Compare Page (`ComparePage.tsx`)
- Title: `"Compare"`
- Subtitle: `"Evaluate governed semantic compilation side by side against a direct text-to-SQL baseline."`
- Input placeholder: `"Enter a plain-English analytical question to run through both pipelines..."`
- Toggle: `"Repeat 3×"`, CTA: `"Run both"`
- Left column: cyan-to-blue `3px` top bar, `rgba(34, 211, 238, 0.12)` header, `"Semantic Layer"`, badge `Governed`
- Right column: neutral `#384A73` `3px` top bar, `--bg-subtle` header, `"Direct Text-to-SQL Baseline"`, badge `Unconstrained`
- Consistency slots: `Run 1`, `Run 2`, `Run 3` (highlights disagreement in error/amber if baseline outputs differ)

### Evaluation Page (`EvaluationPage.tsx`)
- Title: `"Evaluation"`
- Subtitle: `"Measure execution accuracy, determinism, SQL validity, and ambiguity handling across test suites."`
- CTA: `"Run Evaluation"`
- 4 KPI cards: `Execution Accuracy`, `Consistency`, `Invalid SQL Rate`, `Ambiguity Handling` (empty state strictly `"—"`)
- 2 Charts side-by-side:
  1. `"Accuracy by difficulty"` (`Grouped comparison across complexity tiers`)
  2. `"Semantic vs Baseline Comparison"` (`Validation rate and multi-run consistency profile`)
- Results table: `"Test Cases"` (`Case-by-case comparison between governed compilation and baseline output`) with columns `Question`, `Difficulty`, `Semantic Result`, `Baseline Result`, `Status`
