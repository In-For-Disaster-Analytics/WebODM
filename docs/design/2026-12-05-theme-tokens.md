# Design spec: Theme tokens (WS3.1, Release 3)

**Status:** Implemented, 2026-12-05, on `ux/release-3` (local, not pushed; ships in the Release 3 PR). Approved as revision 3 on 2026-12-05; Will approved the expected-differences list the same day. **Deviations from the approved design** (details under Decisions): the `--fork-*` rename also covers `coreplugins/guidedgcp/public/workspace.css`, which WS2.4 added after this spec; `.theme-color-button-danger` takes `--wo-danger` (Will, item b); `?v=r3` is also on the font URLs inside `Roboto.css`, so the preload is reused; only the two `#fff` literals that are text on coloured buttons were converted (there are nine, not five); no status icons were added, because every state already shows one; Roboto ships as 400 and 700 only (500 renders as 400, 600 as 700); Inter's OFL licence text was added next to its files; the text scale has seven names (xs to 2xl) to include base 15 px. Look pass: zero unexpected computed-style changes on 17 screen/role snapshots, no new axe contrast violations, full browser checks 391/0, Jest 112 suites / 875 tests.

**Revision 3 (2026-12-05):** after the architect review (proceed with changes) and the skeptic review (split). Changed: the recommended scope is now the trimmed one (Q16), with the full scope kept as the alternative; a new fork template tag emits the Theme-derived tokens, with a per-field fallback, and the token block moved outside the `theme_css` cache so a fallback can never be cached; every `var(--wo-*)` of a Theme-derived token has a literal fallback; the `--fork-*` rename is one commit after the WS2.x commits; fixed tokens are stated as not admin-overridable; the contrast warning covers only pairs that render, and says plainly that it is warn-only; btn-danger is fixed in `fork.css` (Q3 recommendation changed from a production data edit); fonts are narrowed to one preloaded Roboto 400 file, with Inter kept; the look-regression pass is computed-style snapshots plus axe plus a reviewed screenshot set, with the pixel threshold dropped; rollback and the static-file caching are stated; counts are corrected (13 `--fork-*` declarations; zero real `rem` units in core). Every adopted review point is listed under Decisions.

- Date: 2026-12-05
- Parent plan: `docs/design/2026-12-04-ui-ux-audit-remediation.md` (WS3.1, Release 3)
- Finding: STYLE-2 (no shared style variables)
- Tier: Major (theme token spec, merge-sensitive upstream files, Theme rendering path)
- Items marked `[ASSUMPTION — confirm]` must be resolved before Approved.

## Objective

Give WebODM one token layer, expressed as CSS custom properties with the `--wo-` prefix, for the trimmed Release 3 scope (Q16):

1. **Brand colours come from the Theme record.** A fork template tag emits tokens from the Theme fields the core UI uses, with a per-field fallback. Ten of the 13 Theme fields stay live in the core UI after Release 3 (section 'Proposed design', item 2).
2. **Fixed accessibility-critical colours and scales come from the fork stylesheet**: semantic colours, focus, the danger button, text on coloured buttons, spacing, text sizes. These are not admin-overridable (section 1).
3. **The Theme form warns, without blocking,** when a text pair that renders falls below 4.5:1.
4. **Roboto replaces Inter as the body face** (Q6), with Inter kept in the fallback stack.

Three of the 13 fields stay inert in the core UI after Release 3: **Tertiary** (Q2), **button_default** (Q4) and **button_danger** (fixed in `fork.css`, Q3). They remain in the form.

Constraints from the plan: keep Bootstrap 3 and jQuery, with no framework migration. Ship as one Release 3 PR and one deploy. Keep merge cost low: fork-owned files, call sites only in upstream files.

Non-goals for this spec: no Bootstrap 5 or Tailwind; no edits to vendor files; no new Theme fields; no change to Theme field defaults; no restyle of the 3D viewer (Q8); no Cortal icon migration (Q5); no plugin conversion in Release 3 (Q13); no z-index map and no `.btn` layout rule in Release 3 unless Q7 and Q12 are approved; no Inter deletion.

Plan decision that this spec implements: WS3.1 ships in Release 3, not after an upstream merge (plan Open question 7, resolved after the merge rehearsal).

## User need

- **Primary user** — `[ASSUMPTION — confirm]` Researchers who process drone imagery on Lonestar6 through the portal and read its screens every day. This is inherited from the plan, whose user profile says users were not interviewed.
- **Secondary users** — TACC/DSO staff who edit the Theme record and maintain the fork (the plan's secondary user); fork plugin authors, who need stable token names.
- **Job-to-be-done (staff)** — `[ASSUMPTION — confirm]` Change the portal's brand colours in one place and keep every screen readable and consistent with TACC's portals, without a code change.
- **Current pain** (grounded in the audit and the code):
  - STYLE-2: 39 hex colours, 27 font sizes, 34 `!important` and four icon systems are hard-coded (audit counts; section 5 gives this spec's own counts).
  - STYLE-1: five Theme colour pairs failed 4.5:1, and only the audit caught them. The Theme form has no contrast check (`app/admin.py`, `ThemeModelForm`).
  - `fork.css` hard-codes its own colours, so some Theme fields no longer drive the UI (see Current code). An admin edit to Tertiary does not change links.
- **Definition of success** (user-observable):
  - A staff member changes one of the ten live Theme colours and sees it on the core screens, with no code change.
  - Saving a Theme with a rendering text pair below 4.5:1 shows a warning naming the pair and its ratio. The save still succeeds.
  - Every screen in the look-regression set passes the axe contrast check, and its computed styles and reviewed screenshots match the expected-differences list (Test plan).

## Current code/system summary

Verified by reading the worktree (`ux/release-3`) unless marked:

- **Theme model** (`app/models/theme.py`): 13 `ColorField`s (primary, secondary, tertiary, button_primary, button_default, button_danger, header_background, header_primary, border, highlight, dialog_warning, failed, success), plus CSS and four HTML text fields. `post_save` on Theme (L53–60) calls `update_theme_css()`, which deletes the `theme_css` template-fragment cache key. Setting save does the same (`app/models/setting.py:88`).
- **Production custom content (checked 2026-12-05):** the Theme's custom CSS and all four custom HTML fields are empty. Nothing an admin wrote is overridden today.
- **Cache (checked 2026-12-05):** `CACHES` is django_redis on the broker (`webodm/settings.py:409–415`), shared by all workers. The broker container keeps a volume at `/data`, so a cached fragment can survive a restart.
- **Rendering** (`app/templates/app/base.html`):
  - L79: plugin CSS includes.
  - L84–88: `{% cache 3600 theme_css %}` around `{% include "theme.css" %}` in a `<style>` block.
  - L102–104: the Theme record's custom CSS, uncached.
  - L107: `fork.css`, linked last, so it wins at equal specificity.
- **Templates (checked 2026-12-05):** every template extends `app/base.html` directly or indirectly. `registration_base.html` extends `'base.html'`, which resolves to `app/templates/app/base.html` because `TEMPLATES` DIRS includes `app/templates/app` (`webodm/settings.py:323–325`). Plugin pages extend `app/logged_in_base.html`.
- **`app/templates/app/theme.css`**: about 390 lines. Reads each field through the `{% theme %}` tag (`app/templatetags/settings.py:151–157`), which returns the raw stored value and falls back to `#0000FF` on error. It does no normalisation. `_normalize_hexcolor` (L14–24) is private and returns hex without `#`. It is used by `complementary`, `scaleby` and `scalebyiv`.
- **`fork.css`** (`app/static/app/css/fork.css`): 13 `--fork-*` declarations in `:root` (L11–23), each with a hex value and some with comments. Five `#fff` literals sit outside `:root` (L90, L98, L104, L124, L330). Its header says every pair meets 4.5:1. `--fork-*` is referenced in `fork.css`, `app/static/app/js/css/TaskListItem.scss` (fork region, UX-17) and the `ForkStylesheets.test.js` file list, and by the WS2.x branches that are still to land on `ux/release-3`.
- **Theme fields that no longer drive the core UI** (verified from CSS order; visual confirmation pending on the local stack):
  - `tertiary`: `theme.css` sets `a, a:hover, a:focus` (L109), `.progress-bar-success` (L112) and `.leaflet-popup-content-wrapper a` (L335) to it. `fork.css` overrides all three rules later (L27–32, L108–110).
  - `button_default`: `fork.css` restyles `.btn-default` and its states (L65–86), `.leaflet-bar a.selected` (L88–91) and the pagination active state (L71).
  - `button_danger`: `theme.css` styles `.btn-danger` and its states (L176–190). `fork.css` does not override it, so it is live today. It fails contrast (see table below).
- **2026-12-05 Tertiary change.** During the Release 2 deploy window on 2026-12-05 (about 02:15 UTC), with Will's approval, the production Theme's `tertiary` was changed from `#3498DB` to `#3D6ACC`. All 13 colour values were exported first to a backup on the production host. Because `fork.css` overrides every selector that uses tertiary (above), the change had no visible effect. The record now matches what renders. (Recorded from the deploy notes; not re-checked on production in this pass.)
- **Admin** (`app/admin.py`, L182–219): `ThemeModelForm` uses CodeMirror for CSS and HTML fields, with no colour checks. `ThemeAdmin` blocks deleting the last Theme.
- **Static files (checked 2026-12-05):** `webodm/settings.py` has no `STATICFILES_STORAGE` or `STORAGES` setting. Django's default storage applies, so static filenames are not content-hashed.
- **Bootstrap 3** (`app/static/app/css/bootstrap.min.css`): sets `html{font-size:10px}` (verified). Any `rem` value is one tenth of its intended size.
- **`rem` in core (corrected, 2026-12-05):** there are **no real `rem` units** in core files searched (`fork.css`, `main.scss`, core SCSS, core JS/JSX). An earlier count of 2 in `TaskWizard.jsx` matched the class names `rem-t` and `rem-d`. Nothing is rendered at the wrong size today. The baseline is 0.
- **Fonts**:
  - **Inter is already self-hosted**: `app/static/app/fonts/Inter-normal-latin.woff2`, `Inter-normal-latin-ext.woff2`, `Inter-italic-latin.woff2`, `Inter-italic-latin-ext.woff2`, loaded by `app/static/app/fonts/Inter.css`.
  - `bootstrap.min.css` sets `body{font-family:"Inter","Helvetica Neue",Helvetica,Arial,sans-serif;font-size:15px}` (checked 2026-12-05).
  - No Roboto reference in the core stylesheets or base templates searched.
  - Font Awesome webfonts are in `app/static/app/webfonts/`.
- **Icons**: `font-awesome.min.css` identifies itself as Font Awesome 5. `sb-admin-2.css` also has `fontawesome` font-family rules. Font Awesome classes appear 297 times in 51 JSX files under `app/static/app/js`.
- **Colour and z-index counts** (this spec's own greps, 2026-12-05; not reconciled with the audit's figures):
  - Core SCSS under `app/static/app/js/css`: 46 hex occurrences in 17 files; 32 `!important` in 12 files.
  - Core JS/JSX: about 32 hex in 6 files.
  - `z-index` declarations, non-vendor CSS/SCSS: **35 in 13 files**, including `fork.css` (1), `main.scss` (4) and `ModelView.scss` (7). Excluded: `bootstrap.min.css`, `sb-admin-2.css`, vendor code, and one `z-index` string in `TapisTokenManager.js`, which is not CSS.
  - The JSX search for `zIndex` and `rem` together gave 28 across 3 files (`Map.jsx` 22, `LayersControlPanel.jsx` 4, `CropButton.jsx` 2), not split by pattern.
  - Plugins under `coreplugins/`: 169 hex occurrences in 13 files, including `guidedgcp` (61) and `embeddings` (34) and two vendored `Chart.min.js` files.
- **TACC Core-Styles v2.59** (read for this spec):
  - Colours come from `tokens/v2.json`. Accent: light `#3d6acc`, medium `#003399`. Good (success): dark-x `#26885f`. Warn: dark-x `#996f0a`. Neutral: dark-2x `#222222`.
  - Font: `settings/font.css` loads Roboto from the Google Fonts CDN (weights 300, 400, 500, 700). It defines families and weights only; I found no size scale in it.
  - Spacing: 2, 4, 8, 16, 24, 48 px, with a note that these are Bootstrap-based placeholders until design defines values.
  - Buttons: a postcss mixin (`tools/x-button.css`): inline-flex, centred, `gap: 0.5ch`, minimum widths 75, 110 and 130 px, disabled state in grey.
  - A Bootstrap 3 build variant exists (`dist/components/bootstrap3.css`).
  - Icons: `cortal-icon-font.md` only points to an external wiki page. I did not find the font files or their licence terms in the clone.

## Proposed design

### 1. Token names and sources

**Prefix `--wo-`.** Upstream 4.x already defines unprefixed Django-admin variables under `.admin-area` (`--header-bg`, `--link-fg`, `--body-bg`, `--button-bg`, `--border-color`). A prefix avoids a name clash (merge rehearsal, section 4).

**Retire `--fork-*`.** Rename every `--fork-*` to `--wo-*` in one mechanical commit, placed **after the five WS2.x workstreams (WS2.1–WS2.5) land on `ux/release-3`**, because each of them adds `fork.css` blocks and uses `--fork-*`. No aliases, because all consumers are in the same PR. The rename touches `fork.css`, the fork region of `TaskListItem.scss`, and `ForkStylesheets.test.js`.

**Two sources, both in `:root`:**

*A. Theme-derived (emitted by the fork tag, section 3).* Each `var()` that uses one of these tokens carries a literal fallback (section 3, "stale-cache fallback").

| Token | Theme field | Production value | Model default (tag fallback) | Used for |
|---|---|---|---|---|
| `--wo-text` | primary | `#222222` | `#2c3e50` | body text on `--wo-bg` |
| `--wo-bg` | secondary | `#FFFFFF` | `#ffffff` | page background |
| `--wo-btn-primary` | button_primary | `#2C3E50` | `#2c3e50` | primary button background |
| `--wo-header-bg` | header_background | `#222222` | `#3498db` | header bar |
| `--wo-header-text` | header_primary | `#FFFFFF` | `#ffffff` | header text and icons |
| `--wo-border` | border | `#E7E7E7` | `#e7e7e7` | borders |
| `--wo-panel` | highlight | `#F7F7F7` | `#f7f7f7` | panel and striped-row backgrounds |
| `--wo-notice-success` | success | `#CBFFCD` | `#cbffcd` | success notification background |
| `--wo-notice-failed` | failed | `#FFCBCB` | `#ffcbcb` | failure notification background |
| `--wo-dialog-warning` | dialog_warning | `#F39C12` | `#f39c12` | warning dialog and alert border |

`tertiary` (`--wo-tertiary`), `button_default` and `button_danger` are **not** emitted in Release 3. Tertiary and button_default have no core effect (Q2, Q4). Button_danger is fixed in `fork.css` (section 4). Each is still in the form. Ten Theme fields are emitted, and each one is live in the core UI (section 2, "Which fields drive the UI").

*B. Fixed (in `fork.css` `:root`):*

| Token | Value | Used for |
|---|---|---|
| `--wo-link` | `#3D6ACC` | core links (TACC link blue; Q2) |
| `--wo-link-strong` | `#003399` | links on tinted boxes |
| `--wo-muted` | `#5F6B76` | muted text |
| `--wo-warning` | `#9A5B00` | plan warnings, warning text |
| `--wo-success` | `#0E7C66` (hover `#0B6654`) | success buttons, progress fill |
| `--wo-on-accent` | `#FFFFFF` | text on fixed coloured buttons (`btn-success`, `btn-danger`) and on `btn-primary` |
| `--wo-danger` | `#C0392B` (hover `#A93226`) | danger button background (Q3) |
| `--wo-btn-default-bg` | `#E9EDF0` (border `#C5CDD3`, hover `#D8DEE3`) | secondary buttons, tags, badges; text `--wo-btn-default-text: #2C3E50` |
| `--wo-focus` | `#3D6ACC` | focus ring |
| `--wo-error` / `--wo-error-bg` | `#A12B20` / `#FBEAE8` | failure text and panels |

**Fixed tokens are not admin-overridable.** `fork.css` loads after the Theme custom CSS (`base.html` L102–104, then L107). Any rule an admin writes in the Theme custom CSS is overridden by `fork.css` where both set the same property. Production's custom CSS is empty (checked 2026-12-05), so nothing changes today. The custom CSS still styles everything the fork does not set.

**No duplicate definitions.** A Jest check (Test plan) fails if any `--wo-*` name is defined in both the tag's output and `fork.css`.

**Contrast of proposed pairs.** Ratios from existing `fork.css` comments were measured in WS1.1. The others were computed on 2026-12-05 with the WCAG 2.x relative-luminance formula. The axe checks in `scripts/ux-audit` confirm them on screen during implementation.

| Text on background | Ratio | Source |
|---|---|---|
| `#222222` on `#FFFFFF` | 15.91 | computed |
| `#FFFFFF` on `#222222` (header) | 15.91 | computed |
| `#222222` on `#F7F7F7` (panel) | 14.85 | computed |
| `#FFFFFF` on `#2C3E50` (`--wo-on-accent` on prod `button_primary`) | 10.98 | computed |
| `#3D6ACC` on `#FFFFFF` (link) | 5.08 | `fork.css` comment |
| `#003399` on tinted boxes | 8.4 or more | `fork.css` comment |
| `#5F6B76` on `#FFFFFF` | 5.09 | `fork.css` comment |
| `#9A5B00` on `#FFFFFF` | 5.06 | `fork.css` comment |
| `#FFFFFF` on `#0E7C66` | 5.13 | `fork.css` comment |
| `#2C3E50` on `#E9EDF0` | 9.33 | `fork.css` comment |
| `#A12B20` on `#FBEAE8` | 6.26 | `fork.css` comment |
| `#222222` on `#CBFFCD` / `#FFCBCB` (notices) | 14.19 / 11.10 | computed |
| **`#FFFFFF` on `#E74C3C` (prod `button_danger`, retired by Q3)** | **3.82, fails** | computed |
| `#FFFFFF` on `#C0392B` / `#B03A2E` (candidate `--wo-danger`, Q3) | 5.44 / 6.02 | computed |
| `#3D6ACC` on `#F7F7F7` (link on panel) | 4.74 | computed |
| `#FFFFFF` on `#95A5A6` (prod `button_default`, overridden) | 2.56, fails | WS1.1 |
| TACC `#26885F` with white text | 4.40, fails | plan |
| TACC `#996F0A` text on white | 4.53, at limit | plan |

The fixed tokens keep the fork's colours. TACC's success green and warning text are not adopted (plan, WS1.1 TACC-colours decision).

### 2. Which Theme fields drive the UI after Release 3

Under the recommendation (Q2, Q3, Q4):

- **Live (10):** primary (text, via `theme.css` and `--wo-text`), secondary (page background and button text, via `theme.css`), button_primary (primary button background, via `theme.css` and `--wo-btn-primary`), header_background, header_primary, border, highlight, dialog_warning (`.alert-warning` border, via `theme.css`), success and failed (`.status-label` backgrounds, via `theme.css`; not overridden by `fork.css`). The last two are per `theme.css`; confirm on the local stack.
- **Inert (3):** tertiary (overridden by `fork.css` for links, `.progress-bar-success` and the leaflet popup link), button_default (overridden for the core UI), button_danger (overridden by the fixed `--wo-danger` in `fork.css`).

The fork's fixed tokens override the Theme for button_danger, so a Theme edit to button_danger has no visible effect after Release 3.

### 3. Emission, fallbacks and caching

- **New fork template tag.** The existing `theme` tag returns the raw stored value or `#0000FF` and does no normalisation. `_normalize_hexcolor` is private and returns hex without `#`. So Release 3 adds a new fork-owned module `app/templatetags/wo_tokens.py` with a simple tag, `{% wo_theme_color "primary" %}`:
  - it reads `context['SETTINGS'].theme` the same way the `theme` tag does;
  - it normalises the value to `#rrggbb` (3-digit input expanded; the result always starts with `#`);
  - if the stored value cannot be normalised, it returns the field's model default from `app/models/theme.py`;
  - if the context has no `SETTINGS` or no theme, it returns the model default, logs a warning, and does not raise.
- **Pure helpers in `app/theme_contrast.py`.** Hex normalisation, the WCAG contrast function and `failing_pairs()` live in this module, with **no Django imports**. The tag and the admin call site both import from it.
- **Template.** New file `app/templates/app/wo_theme_tokens.css`: `{% load wo_tokens %}`, then one `:root { --wo-…: {% wo_theme_color "…" %}; }` block for the 10 emitted fields (table A).
- **Placement: outside the cache.** `base.html` gets one `{% include "app/wo_theme_tokens.css" %}` line **after the `{% endcache %}` line (L88), not inside the `theme_css` cache block.** The block costs ten reads from the already-loaded `SETTINGS`, so it renders per request. This means a fallback produced by a context failure is never written to the cache. (Revision 2 put it inside the cache block. Revision 3 moves it, because a context-failure fallback would otherwise be cached for an hour and survive a restart through the `/data` volume.)
- **Stale-cache fallback.** Because `theme.css` is still cached and every `var()` carries a literal fallback, a page rendered from an old cached `theme.css` still looks right. Literal fallbacks are the Release 2 values, for example `var(--wo-text, #222222)`. Note that these are the rendered production values, not the model defaults used by the tag for invalid stored values.
- **Deploy step.** After the restart, clear the `theme_css` fragment (for example, `manage.py shell -c "from app.models.theme import update_theme_css; update_theme_css()"`). This is for hygiene: `theme.css` is unchanged in Release 3, and the token block is not cached.
- No new cache key. The existing Theme and Setting save hooks already invalidate `theme_css`.

### 4. Btn-danger and text on coloured buttons

- **btn-danger (Q3 recommendation, option c).** `fork.css` sets `.btn-danger` to `--wo-danger` background with `--wo-on-accent` text, for example `#C0392B` (5.44) or `#B03A2E` (6.02). This is a fork-owned CSS change, not a production data edit, so a code revert undoes it. The Theme's `button_danger` field is inert after this.
- **Text on coloured buttons.** `btn-success` text is `--wo-on-accent` (replacing two `#fff` literals at L98 and L104). `btn-primary` text is `--wo-on-accent` as well, so an admin's choice of a dark Theme secondary cannot make button text dark on a dark button. The contrast check covers `--wo-on-accent` on the Theme `button_primary` (table: 10.98 on production). Converting the five `#fff` literals to `--wo-bg` was rejected for this reason: `--wo-bg` follows the Theme secondary, so an admin's dark secondary would put dark text on coloured buttons.

### 5. Theme form check

- Module: `app/theme_contrast.py` (pure). Function `failing_pairs(values)` takes a mapping of field names to hex values and returns each rendering text/background pair below 4.5:1.
- **Pairs checked (rendering text only):** primary/secondary; `--wo-on-accent`/button_primary; header_primary/header_background; primary/highlight; primary/success; primary/failed. `dialog_warning` is a border, not text, so it has no pair. `tertiary/secondary` and `secondary/button_default` are removed, because those fields are inert. `button_danger` is removed, because it is fixed.
- **Call site:** `ThemeAdmin.save_model` in `app/admin.py` (about 3 lines), which calls `messages.warning` once per failing pair. Message form (example, not a measured value): "Text on the failed notice is 3.1:1, below 4.5:1 for normal text."
- **Warn only on the pairs that render, every save.** After Release 3 the production values pass every rendering pair (checked from table values: 15.91, 10.98, 15.91, 14.85, 14.19, 11.10), so production shows no warnings. An admin who introduces a failing pair sees the warning on that save. Warnings are not filtered to pairs changed in the save (Q10).
- **Why not `clean()`:** a form `clean()` can only raise errors, and an error would block saving. The warning is shown after save.
- **Warn-only does not prevent an unreadable choice.** The save succeeds, and an admin can ignore the message. A blocking variant is the alternative in Q10.

### 6. Fixed scales (in `fork.css` `:root`)

- **Spacing:** `--wo-space-1` … `--wo-space-6` = 4, 8, 12, 16, 24, 32 px. This is the plan's scale (WS3.1). It does not match TACC's 2/4/8/16/24/48. Q15 asks whether to align.
- **Text:** `--wo-text-xs` … `--wo-text-xl` = 12, 13, 14, 16, 20, 24 px. These sizes come from the plan. TACC v2.59 `settings/font.css` defines no size scale, so there is no TACC source for them `[ASSUMPTION — confirm]`.
- **Base text:** today's body text is 15 px (Inter, set by `bootstrap.min.css`), which is not on the scale. Q14 decides: recommend `--wo-text-base: 15px` so body size does not change in the size scale.
- **Family:** `--wo-font: "Roboto", "Inter", "Helvetica Neue", Helvetica, Arial, sans-serif`. Inter stays in the stack (section 7).
- **Stacking layers, z-index map:** deferred (Q12). Release 3 does not convert any z-index declaration. The six-layer proposal (`--wo-z-base` 0, `--wo-z-raised` 100, `--wo-z-map` 400, `--wo-z-overlay` 800, `--wo-z-dropdown` 1000, `--wo-z-modal` 1050) stays as a proposal `[ASSUMPTION — confirm]`.
- **No new rem.** The Jest check fails on any `rem` in `fork.css` or `wo_theme_tokens.css`. The core baseline is zero real `rem` units (Current code), so the check is "zero".

### 7. Typography

- **Roboto replaces Inter as the body face (Q6).** Reason: Will's direction to match TACC's portals, which use Roboto.
- **Only one file is preloaded.** Roboto 400, latin subset, woff2, with a `<link rel="preload">` in `base.html`. The other Roboto weights load on demand through `@font-face`.
- **Subsets and weights.** `unicode-range` splits each weight into the same latin and latin-ext subsets that the Inter files use. No Roboto italic is added unless a page uses one. Inter 600 maps to Roboto 700 where used.
- **font-display: swap** on every Roboto `@font-face`.
- **File layout.** Roboto files go in `app/static/app/fonts/`, next to the Inter files, with a new `app/static/app/fonts/Roboto.css` that mirrors `Inter.css`.
- **Inter stays.** The Inter woff2 files and `Inter.css` are not deleted in this PR. Inter stays in the fallback stack, so text shows in Inter if a Roboto file fails to load. Deleting Inter is deferred to a later release, after a grep confirms no other reference.
- **Expected differences from the change** (added to the expected-differences list): Roboto reads smaller than Inter at 15 px, so text is visually lighter and smaller. Line breaks and truncation shift in task rows, the wizard and fixed-width buttons. These are expected and are reviewed on the screen set, not treated as regressions by default.
- **Page-weight cost.** Not measured. Step 1 of implementation records the sizes of the Inter files and the Roboto 400 latin file before Will approves Q6.
- **The 10 px root.** Bootstrap 3 sets `html{font-size:10px}`, so `rem` would be one tenth of its intended value. The token scale is px only. The Jest check enforces this.

### 8. Buttons: one rule (trimmed scope)

- Keep Bootstrap 3 classes. One rule means: `.btn` plus exactly one variant: `btn-primary` (Theme button_primary), `btn-default` (fixed neutral, the secondary look), `btn-success` (fixed), `btn-danger` (fixed, section 4).
- `btn-secondary` is used about 10 times in 9 files, including upstream files. Keep it as an alias of the `btn-default` look in `fork.css`, so upstream call sites do not change.
- **TACC's layout rule is deferred (Q7).** If approved, it is scoped to standalone `.btn` with no minimum widths, because the minimum widths would change line breaks in fixed-width layouts (skeptic 6). Colours always come from tokens.
- The WS1.1 focus ring stays as it is.

### 9. Status pattern (trimmed scope)

Every status shows text, an icon and a colour together. Colour is never the only signal.
- Fork components in Release 3: `TaskStatus.jsx` (WS1.8, already text and colour; add the icon), `TaskFailureAdvice.jsx`, `HpcAccessStatus.jsx`.
- Upstream status labels (`TaskListItem.jsx` outside the fork regions) are converted later, after the merge.

### 10. Icons

- **Option A (recommended): Font Awesome 5 only.** The repo already ships Font Awesome 5 webfonts, and Font Awesome classes are used at 297 call sites in 51 JSX files. Release 3 removes duplicate icon sets only where they are unused, and changes no call sites.
- **Option B: TACC Cortal icons.** Would match TACC's portals. Blockers in this review: the font files and their licence were not found in the clone; glyph coverage of the app's icons is unchecked; it would mean renaming about 297 call sites in upstream JSX, which adds merge conflicts. Recommend deferring (Q5).

## Files likely affected

| File | Change | Ownership |
|---|---|---|
| `app/static/app/css/fork.css` | rename `--fork-*` to `--wo-*` (one commit, after WS2.x); add fixed tokens including `--wo-danger` and `--wo-on-accent`; convert the 5 `#fff` literals; `.btn-danger` and `btn-primary`/`btn-success` text rules; `btn-secondary` alias; body font; Roboto preload and `@font-face` via `Roboto.css` | fork-owned |
| `app/templatetags/wo_tokens.py` | new: `wo_theme_color` tag with per-field fallback, no context-failure caching | new, fork |
| `app/templates/app/wo_theme_tokens.css` | new: `:root` block of 10 Theme-derived tokens, literal fallbacks in `var()` uses | new, fork |
| `app/templates/app/base.html` | one `{% include %}` after `{% endcache %}` (L88); one Roboto preload `<link>`; `fork.css` already linked (L107) | upstream, call site (UX-05 file already) |
| `app/theme_contrast.py` | new, pure (no Django imports): hex normalisation, contrast function, `failing_pairs()` | new, fork |
| `app/admin.py` | `ThemeAdmin.save_model` calls `failing_pairs` and `messages.warning` (~3 lines) | upstream, call site |
| `app/static/app/js/css/TaskListItem.scss` | fork region only: `--fork-error` to `--wo-error` (in the rename commit) | upstream, fork region |
| `app/static/app/js/components/TaskStatus.jsx`, `TaskFailureAdvice.jsx`, `HpcAccessStatus.jsx` | icons and token colours | fork-owned |
| `app/static/app/js/tests/ForkStylesheets.test.js` | token checks (see Test plan); rename in the rename commit | fork-owned |
| `app/static/app/fonts/Roboto*.woff2`, `app/static/app/fonts/Roboto.css` | new (Q6); Roboto 400 latin preloaded | new, static |
| `app/static/app/fonts/Inter*` | **not changed** (kept for fallback) | fork-owned static |
| `app/tests/test_theme.py` | extend: tokens emitted, invalid values fall back to model defaults | fork-owned |
| `app/tests/test_theme_contrast.py` | new: pure contrast and pair logic | new, fork |
| `app/tests/test_theme_render.py` | new: renders login, a public iframe map, an admin page and the 500 template; asserts the `--wo-` block is present; asserts no `theme_css` cache write with fallback values | new, fork |
| `scripts/ux-audit/checks.py`, `capture.py` | axe contrast, computed-style snapshots, screenshots after `document.fonts.ready` | fork-owned |
| `docs/upgrade/2026-10-27-webodm-customization-inventory.md` | new UX entries for each upstream call site | fork-owned doc |

**Not touched in Release 3:** `app/templates/app/theme.css`, `app/static/app/css/main.scss`, `app/models/theme.py` (no new fields), any vendor file, `ModelView.scss` (Q8), `sb-admin-2.css`, Bootstrap, `Inter*` files, all coreplugins (Q13), all core z-index declarations (Q12).

## API/schema changes

- **HTTP API:** none.
- **Theme model:** no new fields and no migration. If Q2 requires a new field, it becomes a fork migration after `0066_task_lifecycle` (the latest migration in production since 2026-12-05), as the merge rehearsal recommends.
- **Template tags:** one new fork tag, `wo_theme_color`, in `app/templatetags/wo_tokens.py`.
- **Public contract:** the `--wo-*` names become the documented token names for plugin authors. `--fork-*` is removed.

## Data flow

```
Theme admin save
  -> ThemeAdmin.save_model
       -> theme_contrast.failing_pairs(values) -> messages.warning per failing rendering pair (non-blocking)
  -> Theme / Setting post_save -> update_theme_css() deletes cache key "theme_css"

Page render (base.html <head>)
  -> plugin CSS includes (get_plugins_css_includes)
  -> {% cache 3600 theme_css %}
       -> theme.css (Theme colours for Bootstrap rules; cached)
     {% endcache %}
  -> wo_theme_tokens.css (wo_theme_color tags; per request, never cached)
  -> Theme custom CSS (uncached, as today; empty in production)
  -> fork.css (fixed --wo-* tokens; last, so it wins)

Plugins read var(--wo-*) at compute time. Order does not matter for reading
variables; it matters only when the same token is defined twice.
```

## Risks and tradeoffs

1. **The look changes on every page.** Roboto and the button rules are visible everywhere. Mitigation: the look-regression pass (Test plan) with an expected-differences list, reviewed by Will before deploy. Reverting restores Release 2's look, not the pre-Release-1 look.
2. **Duplicate definitions override silently.** A token defined in both the Theme block and `fork.css` would take whichever comes later. Mitigation: a Jest check fails on any duplicate definition.
3. **Theme fields that are overridden.** Tertiary, button_default and button_danger are inert, so admins may edit values that do not appear in the UI. Mitigation: Q2, Q3 and Q4, and the form help text is reviewed.
4. **Warn-only.** The contrast warning does not stop an unreadable choice (section 5). Mitigation: Q10 offers a blocking variant.
5. **Cache staleness.** `theme.css` is still cached for up to 3600 s and is cleared on any Theme or Setting save. The token block is not cached (section 3). The deploy step clears the fragment (Rollout).
6. **Partial coverage.** Fork-added plugins, the z-index map and the 3D viewer keep hard-coded values after Release 3. Mitigation: the inventory lists what remains.
7. **Icon migration is costly later.** About 297 Font Awesome call sites make a later icon change expensive. That is the main argument for Option A now (Q5).
8. **TACC match vs the 4.5:1 rule.** TACC's success green (4.40) and warning text (4.53) break or sit at the limit. Keeping the fork's colours means Release 3 will not match TACC exactly.
9. **Scope.** The full STYLE-2 scope is too large for one PR. The trimmed scope (Q16) keeps Release 3 bounded.
10. **Merge cost (revised, estimate).** The merge rehearsal's 3–6 h for WS3.1 in the next merge assumed no edits outside `theme.css`, `main.scss`, the Theme model and the ColorField lines. This spec adds three upstream edits: the `base.html` include and preload link (about 0.5 h, the file auto-merges), the `app/admin.py` call site (about 1 h, since the file has conflicts elsewhere), and the `TaskListItem.scss` fork-region rename (about 0.5 h, since the file is upstream-modified). The `--fork-*` rename itself adds no merge cost apart from that file. Revised total for WS3.1 in the next merge: about **4–8 h**, including the base. This is an estimate, not measured.
11. **Fork.css is not content-hashed (checked 2026-12-05).** Browsers can keep an old `fork.css` after deploy or rollback (Rollout, Q18).

## Alternatives considered

- **All tokens from the Theme record.** Rejected: production values fail contrast, and the fork could not guarantee the fixed semantic colours.
- **All tokens fixed in the fork.** Rejected: admins lose colour control, which the Theme record exists for.
- **Keep `--fork-*` names.** Cheaper (no rename), but it leaves two prefixes and a name that describes the fork, not the token. Rejected in favour of `--wo-*`, which is the rehearsal's recommendation.
- **Emit the token file from `theme.css`** (rehearsal). Works, but edits an upstream file that the rehearsal says auto-merges cleanly. Rejected for `base.html`, which the fork already edits.
- **Emit the tokens inside the `theme_css` cache block** (Revision 2). Rejected in Revision 3: a context-failure fallback would be cached for an hour and survive a restart. The per-request block costs ten reads.
- **Import TACC Core-Styles CSS wholesale.** Rejected: it would restyle every component, and the plan forbids a framework migration. Take TACC's values, not its CSS.
- **Use the existing `theme` tag and no new tag.** Rejected: it does no normalisation and returns `#0000FF` on error.
- **Cortal icons now.** Deferred (Option B, Q5).
- **Hold WS3.1 for the upstream merge.** Rejected by Will after the rehearsal (plan Open question 7).
- **Warn from `clean()`.** Rejected: errors block saving. Warnings are shown after save.
- **Full scope in Release 3** (plugins, z-index map, `.btn` layout, Inter deletion). Kept as the alternative in Q16.

## Test plan

**Python (`app/tests`)**
- `test_theme_contrast.py` (new, pure module): contrast maths against known values (black on white = 21:1; `#3D6ACC` on white = 5.08 ± 0.01). `failing_pairs` on the production values returns no pairs. On a Theme with a dark `secondary` and `button_primary`, it flags the `--wo-on-accent` pair.
- `test_theme.py` (extend): a rendered page's `<head>` contains `--wo-header-bg: #222222` for the production Theme. An invalid stored value falls back to the model default for that field, not `#0000FF`. A 3-digit value expands to 6 digits.
- `test_theme_render.py` (new): renders the login page (via `registration_base.html`), a public iframe map, an admin page, and the 500 template. For each: the `--wo-` block is present, and the `theme_css` cache key is not written with fallback values after a render with `SETTINGS` missing.

**Jest (`app/static/app/js/tests`)**
- `ForkStylesheets.test.js` (extend): (1) no `--wo-*` is defined in both `fork.css` and `wo_theme_tokens.css`; (2) every `var(--wo-*)` used in `fork.css`, `wo_theme_tokens.css`, `TaskListItem.scss` and the fork components has a definition in one of those sources; (3) every Theme-derived `var()` has a literal fallback; (4) no `rem` in `fork.css` or `wo_theme_tokens.css` (baseline zero).
- Component tests (extend): `TaskStatus`, `TaskFailureAdvice` and `HpcAccessStatus` render text, icon and colour for each state.

**Look-regression pass (defined before coding)**

Release 3 changes the look on purpose: Roboto changes text on every screen, and the danger and button rules change buttons. The pass therefore checks **only the expected change**, with three methods.

1. **Expected-differences list (before coding).** For each screen in step 4, the implementer writes the elements expected to change and why (e.g. "Roboto replaces Inter: all text, smaller and lighter at 15 px; line breaks shift in task rows; buttons: `btn-danger` colour; no change: layout, colours of links, header, panels"). Will approves the list. Nothing outside it may change.
2. **Computed-style snapshots.** For each screen, the harness records computed font family, size, colour and background of links, buttons, body, headers and notices, after `document.fonts.ready`. The snapshot diff must match the expected-differences list.
3. **Axe.** `scripts/ux-audit/checks.py` runs `color-contrast` on every screen. Zero new violations.
4. **Reviewed screenshot set.** Screenshots are captured after `document.fonts.ready`, with map tiles frozen and timestamps frozen, as owner and as anonymous. Will reviews the set against the expected-differences list. There is no pixel-diff threshold.

**Screen list (proposed; Will confirms, Q17 names the TACC reference pages):**
- Login (Tapis) page; Dashboard and project list; project page with a task list, one task expanded in a failed state and one completed; new-task wizard, step 1 and the review step; edit-task form; share popup; HPC access page; About page; error page; Django admin Theme page, before and after a warning.
- Task map view, outside its controls, and the 3D model view: out of the pixel pass; the axe check covers their controls.
- Fork-added plugin pages (`ckan`, `embeddings`, `upstream`): not in this pass (Q13).

**Roles:** `[ASSUMPTION — confirm]` the look does not vary by role, so the screen set runs as owner and as anonymous. Screens whose markup differs by role (e.g. Share, permissions) run as all five roles on the local stack with seeded users (plan Open question 13).

**Manual, local stack only**
- Set tertiary to `#3498DB`, save, and confirm there is no visible link change (to verify the Current code finding). Restore the value.
- Set `secondary` to a dark colour and confirm the `--wo-on-accent` warning and that button text stays white.

**Acceptance:** the look-regression pass (steps 1–4) matches the approved list; axe shows zero new violations; the Jest and Python checks pass; the three known inert fields show no visible change; full backend and Jest suites pass.

### Expected-differences list (approved by Will, 2026-12-05)

Drafted 2026-12-05 from the code on `ux/r3-ws31`, before any look-changing code is written. Nothing outside this list may change. Will approves it before phase B.

**Changes that apply to several screens.** Every line below refers to one of these.

- **R (Roboto replaces Inter).** All page text that inherits the body face (`bootstrap.min.css` L1 sets `body{font-family:"Inter",...;font-size:15px}`; form controls inherit it). Same 15 px, but Roboto has a smaller x-height and narrower letters, so text reads smaller and lighter and line breaks and truncation shift (task rows, wizard, fixed-width buttons, the HPC access rows). Weights: 400 and 700 are shipped. Inter 600 (`fork.css` `.hpc-access-row-title`, `.hpc-access-state`; `ImportExternalPanel.scss`; `EditPresetDialog.scss`) renders as Roboto 700, so it looks bolder. Inter 500 (`Toaster.scss`) renders as Roboto 400, so toast text looks lighter. Monospace blocks (`TaskListItem.scss` L176, `TaskWizard.scss` L123) do not change. Leaflet controls and the 3D viewer set their own faces; the computed-style snapshot confirms whether they change (unverified today).
- **D (`btn-danger` background).** `#E74C3C` (hover is `theme.css` L184's 10% darker value) becomes `#C0392B` (hover `#A93226`). White text on it goes from 3.82:1 to 5.44:1. Text colour stays white on production values, so only the red changes.
- **A (`--wo-on-accent` text).** `btn-primary`, `btn-success` and `btn-danger` text is fixed white. On the production Theme (secondary `#FFFFFF`) it is already white, so **no visible change**; the rule only matters when an admin sets a dark Secondary.
- **S (`btn-secondary` alias).** `btn-secondary` is styled today by `theme.css` L92 as the Theme `secondary` colour (white on production) with `primary` text and a white border. It becomes the `btn-default` look: `#E9EDF0` background, `#C5CDD3` border, `#2C3E50` text, hover `#D8DEE3`. This is a visible change from a white button to a light grey one, wherever `btn-secondary` is shown.
- **I (status icons).** Phase B adds a status-keyed icon. Today `TaskStatus.jsx` already prints an icon passed by its caller, `TaskFailureAdvice.jsx` already has a fixed `fa-support` icon, and `HpcAccessStatus.jsx` already shows a per-state icon (`fa-check-circle`, `fa-exclamation-triangle`, `fa-question-circle`, `fa-ban`, spinner). So the expected change is small and limited to cases that show no state icon today (to be named from the snapshot in phase B); the three components keep their current layout and colours.

**Screens.** `Changes` lists what is expected to change; `Must not change` lists what stays.

1. **Login (Tapis) page** (`registration/login.html`, "Login with Tapis" `btn-primary btn-lg`).
   - Changes: R (heading, help text, button label); line breaks in the intro text may shift.
   - Must not change: the button colour (`btn-primary`, Theme `button_primary` `#2C3E50`, white text, A has no effect), layout, link colours, the header, the page background.
2. **Dashboard and project list** (`dashboard.html`, `ProjectListItem.jsx`, `Dashboard.jsx`).
   - Changes: R (project names, descriptions, counts, buttons, tags, pagination); S only if a `btn-secondary` is on the page (none in `ProjectListItem.jsx`); D for the upload-cancel button (`ProjectListItem.jsx` L908 `btn btn-danger btn-sm`, shown only while uploading, so only in an upload state).
   - Must not change: `btn-default` buttons (Add Project and similar keep `#E9EDF0`), `btn-primary` ("Add processing node" in the empty state, `dashboard.html` L22), tag badges, pagination, header, panels, link colour `#3D6ACC`.
3. **Project page, task list: one failed task expanded, one completed** (`TaskListItem.jsx`, `TaskStatus.jsx`, `TaskFailureAdvice.jsx`).
   - Changes: R (task names, status text, details, the failure summary and next step; line breaks in rows shift). S: the task-actions dropdown toggle (`TaskListItem.jsx` L1062 `btn task-actions btn-secondary btn-xs dropdown-toggle`) goes from a white button to the light grey one. D: the Delete action (`TaskListItem.jsx` L661 `btn-danger`, in the actions menu and shown only for users with delete permission). I: as above.
   - Must not change: the status label colours (Theme success/failed notices), the progress bar fill (`--wo-success`), the failure panel colours (`--wo-error`, `--wo-error-bg`), the `fa-support` icon placement, row layout and expand/collapse behaviour, Restart and other `btn-default` buttons, the splat-failed chip.
4. **New-task wizard, step 1 and the review step** (`TaskWizard.jsx`, `EditTaskForm.jsx`, `NewTaskPanel.jsx`).
   - Changes: R (labels, helper text, review summary, step names; line breaks shift). S: "Add tags" (`EditTaskForm.jsx` L897 `btn btn-sm btn-secondary`) goes white to light grey. D: the legacy upload panel's Cancel (`NewTaskPanel.jsx` L459 `btn btn-danger`) where that panel shows.
   - Must not change: the wizard layout and collapsed header, the Cancel/Back/Next positions , `btn-primary` Next, `btn-default` Back, the quality-warning colour (`--wo-warning`), muted text colour (`--wo-muted`), the map preview.
5. **Edit-task form** (`EditTaskForm.jsx`).
   - Changes: R; S for "Add tags".
   - Must not change: field layout, input borders, `btn-primary` Save, tag badge colours.
6. **Share popup** (`SharePopup.jsx`, `ShareButton.jsx`).
   - Changes: R (popup text, link field label). S: the Share button when the map is private (`ShareButton.jsx` L75 `btn-secondary`) goes white to light grey; when public it stays `btn-primary`. `SharePopup.jsx` L203 and L216 `btn-primary` do not change (A has no effect).
   - Must not change: the popup layout and size, the CKAN link block (`.share-ckan-link`), focus ring colour (`--wo-focus`).
7. **HPC access page** (`fork_hpc_access.html`, `HpcAccessStatus.jsx`, `HpcAccessBanner.jsx`).
   - Changes: R (row titles and state words: Inter 600 becomes Roboto 700, so they look bolder; line breaks in row text shift). I: only where a state shows no icon today.
   - Must not change: the checklist layout, the row border and `#fff` background, state icon colours (`--wo-success`, `--wo-warning`, `--wo-error`, `--wo-muted`), `btn-primary` "Set up HPC access" (`HpcAccessBanner.jsx`), the focus ring.
8. **About page** (`about.html`, `fork_about.html`).
   - Changes: R (all text, the help box text).
   - Must not change: the help box colours (`--wo-btn-default-bg`, `-border`, `-text`), link colour inside it (`--wo-link-strong`), layout.
9. **Error pages: 403, 404, 500, signed-in error** (`403.html`, `404.html`, `500.html`, `error_signed_in.html`).
   - Changes: R. `error_signed_in.html` L13 `btn-primary` and L14 `btn-default` keep their colours (A has no effect).
   - Must not change: centred layout, the support address text, link colours.
10. **Django admin Theme page, before and after a warning** (`/admin/app/theme/.../change/`).
    - Changes: none from R, D, A or S, because Django admin templates do not extend `app/base.html` (`app/templates/admin` has only widgets), so they load neither `fork.css` nor the Roboto files. The one new element is the yellow Django warning message line (UX-50) after a save that has a failing pair; before a warning the page is unchanged.
    - Must not change: the form layout and the CodeMirror fields.

**Must not change anywhere:** layout and spacing, link colour `#3D6ACC` and its tinted-box variant, the header (`#222222`, white text), panels and borders (Theme-driven `#F7F7F7`, `#E7E7E7`), the Theme-driven notice colours, the focus ring, `btn-default`, `btn-success` (`#0E7C66`), `btn-primary` (`#2C3E50`), body size 15 px, and the plugin pages not in the pass (`ckan`, `embeddings`, `upstream`; their `btn-secondary` buttons will change through S, since the alias is global, and need a look; see Q13).

**Also changes, not on the screen list.** (a) `EditPermissionsPanel.jsx` L35 reads the computed `btn-danger` background (`Css.getValue('btn-danger', 'backgroundColor')`) as its "failed" colour, so it follows D. (b) The `.theme-color-button-danger` class (`PluginBrowser.jsx` "Deprecated" tag, `logged_in_base.html` offline-node icon) is **not** covered by D: it still reads Theme `button_danger` (`#E74C3C` as text colour, about 3.8:1 on white), so Release 3 leaves it as it is. Will decides whether to fix it in Release 3.

**TACC reference pages (Q17)** for the reviewed screenshot set:
- https://tacc.utexas.edu/ (Roboto, TACC blue links, button style)
- https://docs.tacc.utexas.edu/hpc/lonestar6/ (documentation body text and links in Roboto)
- https://portal.tacc.utexas.edu/ (the TACC User Portal landing page; confirmed by Will, 2026-12-05)

Phase A checks that are already done: the Roboto weight check (400 and 700 are enough; only `Toaster.scss` uses 500) and the page-weight figures (Decisions).

## Documentation plan

- **Customization inventory:** new UX entries for each upstream call site (`base.html`, `app/admin.py`, `TaskListItem.scss`), with IDs assigned in the PR per the plan's principles. An umbrella entry for the `fork.css` token block.
- **`fork.css` header:** a short token reference (names, sources, fallbacks, the rule that each token has one definition, and that fixed tokens are not admin-overridable).
- **Theme admin help:** the warning text is new admin-facing text, so a docs-writer pass covers it. No separate user guide is in scope (plan Open question 16).
- **DSO-Architecture docs:** not affected. No port, URL, env var, auth or deploy change.

## Rollout/rollback plan

- **Rollout order on `ux/release-3`:**
  1. The five WS2.x workstreams land first (they use `--fork-*`).
  2. One mechanical commit renames `--fork-*` to `--wo-*` (fork.css, TaskListItem.scss fork region, ForkStylesheets test).
  3. The WS3.1 commits: `wo_tokens.py` tag and `theme_contrast.py`; the `wo_theme_tokens.css` template and the `base.html` lines; fixed tokens, btn-danger and `--wo-on-accent`; Roboto files and `Roboto.css`; the admin warning.
  4. One Release 3 PR, one deploy, after Will approves the PR and the deploy (approval gates).
- **No database migration.** WS3.1 does not change the Theme record. No production Theme value is changed by this release.
- **Deploy step after restart:** clear the `theme_css` fragment (`manage.py shell -c "from app.models.theme import update_theme_css; update_theme_css()"`). This is hygiene, because `theme.css` is unchanged and the token block is not cached.
- **Before deploy:** local-stack tests green; axe shows zero new violations; the look-regression pass matches the approved list; Will reviews the screenshot set.
- **After deploy:** look-only checks on production, as anonymous and as Will's staff view (plan rule).
- **Rollback:**
  - Revert the WS3.1 commits on `ux/release-3` and redeploy. There is no data to restore. The Theme record is unchanged by WS3.1, so a revert does not need a Theme edit.
  - A revert does **not** undo the 2026-12-05 Tertiary edit. That edit had no visible effect and is a separate record change. A revert of it would need Will's approval and the exported values.
  - **Static caching.** `fork.css` is not content-hashed (`webodm/settings.py` has no `STATICFILES_STORAGE` or `STORAGES`). Browsers may keep the new `fork.css` after a rollback, or the old one after a deploy. Cache headers for static files are not verified in this pass. Q18 recommends a version query string on the `fork.css` and Roboto links.
  - Reverting restores Release 2's look. Clear the `theme_css` fragment after a revert too, for hygiene.

## Open questions

Each question has a recommendation. Will decides.

1. **Token prefix and `--fork-*`.** Recommend: `--wo-*`, with `--fork-*` renamed in one commit after the WS2.x commits, and no aliases.
2. **Tertiary.** Currently has no core effect, because `fork.css` overrides every rule that uses it. Recommend: keep core links on the fixed `--wo-link` (`#3D6ACC`, 5.08:1), leave Tertiary inert, and say so in the Theme help text. Alternative: make Tertiary drive links, which means removing the fixed link rule.
3. **`button_danger` (production `#E74C3C`, 3.82 with white).** Recommend (c): fix btn-danger in `fork.css` with white text on a fixed darker red, `#C0392B` (5.44) or `#B03A2E` (6.02). Will picks one. This is a code change, so a revert undoes it. Not recommended: (a) leave button_danger as it is; no warning would fire, because it is not in the pair list, but the production button would keep failing contrast; (b) change the production value to a darker red. (b) is a data change and a revert would not undo it, so it needs its own approval and the export.
4. **`button_default`.** Overridden by the fork (2.56 if it rendered). Recommend: keep the field and its value, and retire it later with a migration. It is inert, so the form does not need to warn about it.
5. **Icons.** Recommend Option A (Font Awesome 5 only) for Release 3. Cortal is deferred until TACC confirms the licence and that the font covers the app's icons.
6. **Roboto replaces Inter?** Recommend yes: Roboto 400 latin preloaded, the other weights on demand, `unicode-range` subsets, `font-display: swap`, Inter kept in the fallback stack, Inter files kept. Costs: the Roboto licence check (Apache 2.0 `[ASSUMPTION — confirm]`), page-weight measurement, and the expected visual changes (smaller, lighter text; shifted line breaks). If rejected, Inter stays.
7. **TACC button layout (`.btn` minimum widths and gap).** Recommend no in Release 3. If Will wants it, scope it to standalone `.btn` with no minimum widths, because the minimum widths change line breaks.
8. **3D viewer (`ModelView.scss`, 7 z-index, 11 hex) and the Potree sidebar.** Recommend out of Release 3, as the merge rehearsal requires. Revisit after the merge.
9. **Model defaults.** Production values differ from the model defaults for three fields: primary (`#222222` vs `#2c3e50`), tertiary (`#3D6ACC` vs `#3498db`) and header_background (`#222222` vs `#3498db`). Recommend no change to the 13 `ColorField` defaults in Release 3, so the merge does not touch those lines. Effect on fresh installs: the default header pair (`#FFFFFF` on the default `#3498db` header background, computed 3.16:1) fails, so the warning fires on the first save of a fresh Theme. Tertiary (default `#3498db`, 3.15) is inert and not in the pair list, so it does not warn. The tag fallbacks are the model defaults.
10. **Warning behaviour.** Recommend a `messages.warning` after save, on rendering pairs only, every save, and warn-only. Alternative: a blocking form error (stops an unreadable save but blocks the admin's save on an edge case).
11. **Emission location.** Recommend the per-request block after `{% endcache %}` (section 3), so a fallback is never cached. Alternative: inside the cache block, with the risk in Revision 2.
12. **Z-index layer values and the map.** Deferred. Recommend the six proposed values when the z-index map is done (a later release).
13. **Plugin conversion scope.** Checked 2026-12-05 from git history: `ckan` (added 2026-07-16), `upstream` (2026-07-14), `embeddings` (2026-07-22) and `guidedgcp` (2026-12-03) were all added by the fork. None of them reads a Theme value today (a grep of `coreplugins/` for Theme tags and the variable patterns found no matches; not exhaustive). Recommend: `guidedgcp` in a later release; `ckan`, `embeddings` and `upstream` after WS2.3 lands.
14. **Base text size.** Today's body text is 15 px (Inter, from `bootstrap.min.css`), which is not on the proposed scale. Recommend `--wo-text-base: 15px` so body text does not change size in this release; revisit with a later size review.
15. **Spacing scale.** The plan's scale (4/8/12/16/24/32) differs from TACC's (2/4/8/16/24/48). Recommend keeping the plan's scale. Alternative: align to TACC, which drops 12 and 32 and changes layouts in several files.
16. **Release 3 scope: trimmed or full.** Recommend **trimmed**: the `--fork-*` rename after WS2.x; fixed tokens; the Theme-derived block; the rendering-pairs warning; Roboto; btn-danger fixed in `fork.css`; `--wo-on-accent`. Deferred: plugin conversion, the conditional core-file list, the z-index map, the `.btn` layout rule, and Inter deletion. Alternative (full): all of the deferred items in Release 3, which adds the plugin files (`guidedgcp` 61 hex and more) and the core z-index map (35 declarations, 7 of them in `ModelView.scss`).
17. **TACC reference pages.** Recommend: Will names 2–3 TACC portal pages, and the reviewed screenshot set compares against them. Without named pages, "look like TACC's portals" has no test.
18. **Cache-busting for `fork.css` and Roboto.** Recommend a version query string on the `fork.css` and Roboto links in `base.html` (one line each, set to the release), so a deploy or rollback does not depend on browser caches. Requires approval, because it is a `base.html` change beyond the token include.

## Decisions

- **[DECISION — skeptic, main recommendation, 2026-12-05]** Recommended Release 3 scope is the trimmed one (Q16); the full scope is the alternative.
- **[DECISION — architect 1, 2026-12-05]** A new fork template tag (`wo_theme_color`, in `app/templatetags/wo_tokens.py`) emits the Theme-derived tokens, with per-field model-default fallbacks and 6-digit hex normalisation. The existing `theme` tag and the private `_normalize_hexcolor` are not reused as they are.
- **[DECISION — skeptic 1, 2026-12-05]** Every `var(--wo-*)` of a Theme-derived token has a literal fallback equal to the Release 2 rendered value (e.g. `var(--wo-text, #222222)`).
- **[DECISION — skeptic 1, 2026-12-05]** The deploy step clears the `theme_css` fragment after the restart (Rollout).
- **[DECISION — skeptic 1 and architect 2, 2026-12-05]** The Jest check covers every `var(--wo-*)` having a definition, and no `--wo-*` defined in two sources.
- **[DECISION — architect 3, 2026-12-05]** Fixed tokens are not admin-overridable through the Theme custom CSS, because `fork.css` loads after it (`base.html` L102–107). Production's custom CSS and HTML are empty (checked 2026-12-05).
- **[DECISION — architect 4 and skeptic 2, 2026-12-05]** The pages to test are the login page (via `registration_base.html`, which extends `base.html`), a public iframe map, an admin page and the 500 template. The test asserts the `--wo-` block is present (`test_theme_render.py`). The template inheritance fact is verified (Current code).
- **[DECISION — architect 5 and skeptic 4, 2026-12-05]** `app/theme_contrast.py` has no Django imports. The pair list covers only rendering pairs. Tertiary, button_default and button_danger are removed from the list. Warn-only is stated as warn-only.
- **[DECISION — architect 6 and skeptic 10, 2026-12-05]** Fonts: one Roboto 400 latin file is preloaded; `font-display: swap`; `unicode-range` subsets; no italic unless used; Inter kept in the stack and the files kept; the expected-differences list includes Roboto's smaller reading size and shifted line breaks.
- **[DECISION — architect 7, 2026-12-05]** The two `rem` matches in `TaskWizard.jsx` are class names (`rem-t`, `rem-d`), not units. No value renders at a tenth of its size today. The baseline is zero.
- **[DECISION — skeptic 3, 2026-12-05]** `--wo-on-accent` (fixed white) is the text colour on coloured buttons (`btn-primary`, `btn-success`, `btn-danger`). The `#fff` conversion to `--wo-bg` is rejected.
- **[DECISION — skeptic 6, 2026-12-05]** The `.btn` layout rule is deferred (Q7). If kept, it is scoped to standalone `.btn` with no minimum widths.
- **[DECISION — skeptic 9, 2026-12-05]** The look-regression pass uses an expected-differences list, computed-style snapshots, axe and a reviewed screenshot set taken after `document.fonts.ready`, with map tiles and timestamps frozen. The 0.1% pixel threshold is dropped.
- **[DECISION — skeptic 11, 2026-12-05]** Rollback states that a code revert does not undo the 2026-12-05 Tertiary edit and does not clear browser-cached static files. `fork.css` is not content-hashed (checked). Q18 recommends a version query string.
- **[DECISION — skeptic 12, 2026-12-05]** The `--fork-*` count is 13 declarations (not 17 values). Corrected here and in Current code.
- **[DECISION — skeptic, Q3, 2026-12-05]** btn-danger is fixed in `fork.css` (option c). The Rollout approval gate for a production `button_danger` edit is removed. Option (b) is the not-recommended alternative (Q3).
- **[DECISION — architect and skeptic, 2026-12-05]** The rename of `--fork-*` is one commit after the WS2.x commits (Rollout).
- **[DECISION — architect and skeptic, 2026-12-05]** The Theme-derived token block is emitted per request, outside the `theme_css` cache block (`base.html`, after `{% endcache %}`). Revision 2 placed it inside the cache. This change was made to stop a context-failure fallback from being cached.
- **[DECISION — plan, 2026-12-04]** WS3.1 ships in Release 3 (plan Open question 7; confirmed by Will after the merge rehearsal).
- **[DECISION — plan, 2026-12-04]** Keep Bootstrap 3 and jQuery; no framework migration.
- **[DECISION — plan, Principles]** Fork changes go in fork-owned files. Upstream files get call sites only, each with an inventory entry.
- **[DECISION — Will, 2026-12-04]** Release 3 aims to match TACC's portals: Roboto, TACC buttons, possibly Cortal icons. Roboto is in scope; TACC buttons are deferred (Q7); the icon choice is open (Q5); the reference pages are open (Q17).
- **[DECISION — plan, WS1.1]** TACC's success green and warning text are not adopted; the fork keeps its own colours. TACC's link blue `#3D6ACC` is adopted.
- **[DECISION — deploy record, 2026-12-05]** Production Theme `tertiary` changed from `#3498DB` to `#3D6ACC` during the Release 2 deploy window, with Will's approval; 13 values exported first. No visible effect (see Current code).
- **[DECISION — implementation, phase A, 2026-12-05]** The expected-differences list is drafted (Test plan, "Expected-differences list (draft for Will's approval)") and awaits Will. Phase B (anything that changes rendering) does not start until he approves it.
- **[DEVIATION — implementation, phase A, 2026-12-05]** The `--fork-*` rename also covers `coreplugins/guidedgcp/public/workspace.css` (4 lines, added by WS2.4 after this spec was written) and the inventory text. Name map: `--fork-secondary-*` became `--wo-btn-default-*` (table B); `--fork-link`, `-link-strong`, `-muted`, `-warning`, `-success`, `-success-hover`, `-focus`, `-error`, `-error-bg` kept their stems.
- **[DECISION — implementation, phase A, 2026-12-05]** Inventory ids used: UX-49 (token block, tag, template, `theme_contrast.py`, `base.html` include) and UX-50 (`ThemeAdmin.save_model` warning).
- **[FINDING — implementation, phase A, 2026-12-05]** Roboto's licence is **SIL Open Font License 1.1**, not Apache 2.0 (google/fonts `ofl/roboto/METADATA.pb` says `license: "OFL"`; `OFL.txt` reads "Copyright 2011 The Roboto Project Authors (https://github.com/googlefonts/roboto-classic)"). OFL allows bundling, use and redistribution, including in web apps, and requires the licence text and copyright to travel with the font files; no Reserved Font Name is declared. The text is saved next to the files as `app/static/app/fonts/Roboto-OFL.txt`. The repo ships no licence file for Inter (also OFL); adding one is a separate small follow-up.
- **[FINDING — implementation, phase A, 2026-12-05]** Page weight (bytes): Inter normal latin 72,920 and latin-ext 133,336 (italic 79,716 and 146,460). Roboto 400 latin 16,448 and latin-ext 10,052; 700 latin 16,748 and latin-ext 10,264. The preloaded file (Roboto 400 latin) is 16,448 B against Inter's 72,920 B; both weights in latin total 33,196 B. Files are Google Fonts static woff2 instances (v51), one per weight and subset, not the variable font (variable latin would be 37,520 B). Weight 500 is not shipped (only `Toaster.scss` uses it; it renders as 400).
- **[FINDING — implementation, phase A, 2026-12-05]** `btn-secondary` today follows the Theme `secondary` colour (`theme.css` L92), so the alias to the `btn-default` look is a visible change (white to light grey). The five `#fff` literals named in the spec are now nine in `fork.css` (WS2.x added four more, on map and panel backgrounds); phase B converts only those that are text on coloured buttons, and leaves white backgrounds alone.
- **[DECISION — implementation, phase A, 2026-12-05]** Text scale names: `--wo-text-xs` 12, `-sm` 13, `-md` 14, `-base` 15, `-lg` 16, `-xl` 20, `-2xl` 24 px (the spec's "xs … xl" lists six sizes; the sixth needed a name). `--wo-danger-hover` is `#A93226`.
- **[DECISION — implementation, phase B, 2026-12-05]** Roboto is wired by `fonts/Roboto.css` (400 and 700, latin and latin-ext, `font-display: swap`); `body{font-family:var(--wo-font)}` is in `fork.css`; `base.html` gets one preload for Roboto 400 latin, the `Roboto.css` link and `?v=r3` on the `fork.css`, `Roboto.css` and preload URLs. The font URLs inside `Roboto.css` also carry `?v=r3`, so the preload URL matches the URL `@font-face` requests (otherwise the preload would be a wasted second download). Inter's OFL text is added as `fonts/Inter-OFL.txt` from google/fonts `ofl/inter/OFL.txt` ("Copyright 2020 The Inter Project Authors", https://github.com/rsms/inter).
- **[DECISION — implementation, phase B, 2026-12-05]** `fork.css` sets `btn-danger` on `--wo-danger` / `--wo-danger-hover`, `btn-primary`, `btn-success` and `btn-danger` text on `--wo-on-accent`, `.theme-color-button-danger` on `--wo-danger`, and `btn-secondary` as an alias in the `btn-default` selector groups. Only the two `#fff` literals that are text on coloured buttons (`btn-success`) were converted. Left as they are: the focus-ring box-shadow, `.leaflet-bar a.selected` text, the white backgrounds, and the `#fff` in `coreplugins/guidedgcp/public/workspace.css` (plugin conversion is Q13).
- **[DECISION — implementation, phase B, 2026-12-05]** Status icons: no change. `TaskListItem.jsx` passes an icon for every task status (`statusCodes.icon`, plus the warning, hourglass and cog overrides), `TaskFailureAdvice` always shows its icon and `HpcAccessStatus` has one per state, so no state shows none today.
- **[DECISION — implementation, phase B, 2026-12-05]** Look-regression harness: `scripts/ux-audit/looks.py` (`snap LABEL`, `diff BEFORE AFTER`, `tacc`), with `axe_scan` added to `lib.py`. The diff classes are R (Roboto: family, size, line height, box size), D, D(b) and S; anything else is UNEXPECTED. Outputs go to `scripts/ux-audit/out/looks/` (git-ignored).
- **[RESULT — implementation, phase B, 2026-12-05]** Look-regression pass: 17 screen/role snapshots (login, dashboard, project tasks, three task states with the actions menu, wizard step 1 and Review, edit task, share popup, HPC access with and without credentials, About, 404, as owner, anonymous and staff, plus a button specimen on the login and dashboard pages) compared before (phase A) and after. Every difference is R (font family becomes Roboto, with the Inter fallback), D (`btn-danger` `#E74C3C` to `#C0392B`), D(b) (`.theme-color-button-danger` to `#C0392B`) or S (`btn-secondary` white to `#E9EDF0`, border `#C5CDD3`). No colour, size or weight change outside the list; zero UNEXPECTED. Axe `color-contrast`: no new violation on any screen; the two failed-task screens drop from 2 to 1 (the old red). Full Jest 875 of 875, Django `test_theme`, `test_theme_contrast`, `test_theme_render`, `test_nav_system_pages`, `test_framed_public_pages` 47 OK, full `checks.py` on a freshly seeded stack with the lifecycle flag on 391 passed, 0 failed. Not covered: hover and disabled states, Leaflet controls, the 3D viewer, the 500 page through a browser, the Django admin pages (they do not load `fork.css`), plugin pages.
- **[PROPOSED — this spec, pending approval]** Prefix `--wo-`; retire `--fork-*` (Q1).
- **[PROPOSED — this spec, pending approval]** No new Theme fields, no migration, no change to Theme defaults in Release 3 (Q9).
- **[PROPOSED — this spec, pending approval]** `ModelView.scss` and the 3D viewer out of Release 3 (Q8).
- **[PROPOSED — this spec, pending approval]** The fallback for an invalid stored value is the field's model default, not `#0000FF` `[ASSUMPTION — confirm]`.
- **[DECISION — Will, 2026-12-05]** The expected-differences list is approved as drafted, including the global `btn-secondary` alias (white to the light-grey `btn-default` look, plugins included). Item (b) is in scope: `.theme-color-button-danger` (the "Deprecated" plugin tag and the offline-node icon) takes the fixed `--wo-danger` (`#C0392B`) in `fork.css`. The third reference page is the TACC User Portal landing page. Phase B may start.

## User feedback / decisions

Will answered on 2026-12-05 ("Approve all", with the three choices below), so each question takes its recommendation:

- Q1 (token prefix): `--wo-`; `--fork-*` is renamed in one mechanical commit after the WS2.x commits.
- Q2 (Tertiary): stays inert; links use the fixed `--wo-link` (#3D6ACC).
- Q3 (`button_danger`): (c) a fixed `--wo-danger` in `fork.css`, **#C0392B** (5.44:1 with white); no production data edit.
- Q4 (`button_default`): the field stays and stays inert; retire it later with a migration.
- Q5 (icons): Font Awesome 5 only; TACC's icon set later, after a licence and glyph check.
- Q6 (Roboto replaces Inter): yes, self-hosted, after the licence check and page-weight measurement; Inter stays in the fallback stack and its files stay.
- Q7 (TACC button layout): not in Release 3.
- Q8 (3D viewer): not in Release 3.
- Q9 (model defaults): unchanged.
- Q10 (warning behaviour): after save, for pairs that render only, and it does not block saving.
- Q11 (emission location): per request, after `{% endcache %}`.
- Q12 (z-index values and map): deferred to a later release.
- Q13 (plugin conversion scope): later; `ckan`, `embeddings` and `upstream` after WS2.3.
- Q14 (base text size): stays 15 px (`--wo-text-base`).
- Q15 (spacing scale): the plan's 4/8/12/16/24/32 px.
- Q16 (scope): **trimmed**.
- Q17 (TACC reference pages): tacc.utexas.edu pages; the implementer lists two or three (for example https://tacc.utexas.edu/ and https://docs.tacc.utexas.edu/hpc/lonestar6/) in the reviewed screenshot set.
- Q18 (cache-busting): a version query string on the `fork.css` and Roboto links (a `base.html` call site).
- Phase B gate (2026-12-05): Will approved the expected-differences list, the `.theme-color-button-danger` fix with `#C0392B`, and https://portal.tacc.utexas.edu/ as the third reference page.
- Implemented (2026-12-05): integrated on `ux/release-3`; Status set to Implemented with the deviations above.
