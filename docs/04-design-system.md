# CivicPulse — UI/UX Design System & Accessibility Spec

**Owner:** Agent 4 — UI/UX Designer  
**Phase:** 4 (UI/UX Design System)

## 1. Visual Direction
A calm, high-trust **modern GovTech SaaS aesthetic**: airy white cards on cool slate canvas (`#f6f8fb`), deep navy navigation chrome (`#0f172a`), crisp electric cobalt actions (`#2563eb`), emerald resolution verification (`#059669`), and subtle indigo accents exclusively reserved for **AI Intelligence / Explainability** badges so users instantly recognize algorithmic vs. human data.

## 2. Color & Semantic Tokens (`static/css/tokens.css`)
- **Surfaces:** `--bg-canvas: #f5f7fb`, `--bg-surface: #ffffff`, `--bg-subtle: #eef2f7`, `--bg-sidebar: #0b1220`
- **Text (WCAG AA ≥ 4.5:1):** `--text-primary: #0f172a`, `--text-secondary: #475569`, `--text-muted: #64748b`
- **Brand:** `--brand: #2563eb`, `--brand-hover: #1d4ed8`, `--brand-soft: #eff6ff`
- **AI Intelligence:** `--ai: #4f46e5`, `--ai-soft: #eef2ff`, `--ai-border: #c7d2fe`
- **Severity Scale:** `low` (Slate/Teal), `medium` (Amber `#d97706`), `high` (Orange `#ea580c`), `critical` (Rose `#e11d48`)
- **Status Scale:** `submitted` (Blue), `triaged` (Indigo), `assigned` (Cyan), `in_progress` (Amber), `pending_verification` (Purple), `resolved` (Emerald), `duplicate` (Slate), `rejected` (Rose), `reopened` (Orange)

## 3. Typography & Spacing
- Font stack: `'Inter', 'Segoe UI', system-ui, -apple-system, BlinkMacSystemFont, sans-serif` (zero external font dependency so offline renders crisply).
- Monospace for tracking codes, coordinates, API info: `'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace`.
- Tabular numerals (`font-variant-numeric: tabular-nums`) on all KPI counters, table numbers, timestamps, and charts.
- 4px base spacing grid (`--sp-1: 4px` … `--sp-12: 48px`).

## 4. Layout Shell & Navigation
- **Public Shell:** Clean sticky top navbar (brand mark, Live Map, Features, How It Works, Sign In, Report an Issue CTA).
- **Authenticated Workspace Shell:**
  - Persistent 256px dark slate sidebar (role-tailored navigation groups: Citizen / Maintenance / Admin)
  - Sticky top command bar (page title/breadcrumb, global search trigger, notification bell with live unread badge, user role pill)
  - Main fluid content grid (`max-width: 1440px`)
  - Responsive mobile drawer (`<= 960px`) with hamburger toggle & touch-sized targets (`>= 40px`)

## 5. Accessibility Checklist (WCAG 2.1 AA)
- Skip-to-content link, semantic `<header>`, `<nav>`, `<main>`, `<aside>`, `<button>`, `<label for>` bindings.
- Visible `:focus-visible` focus rings (`0 0 0 3px rgba(37, 99, 235, 0.35)`).
- Keyboard Escape closes modals/drawers; Enter activates buttons and rows.
- `aria-live="polite"` toast region, `role="dialog" aria-modal="true"` on modals, descriptive `alt` text on photos.
- Color is never the sole indicator: every status and severity badge combines color + concise text label + dot/icon.
- Every view implements **loading**, **empty**, **error**, and **success** states.
