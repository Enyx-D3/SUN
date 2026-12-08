# SUN — 28-pass simulated expert council
These are distinct simulated perspectives, not real consultations, market observations or independent agents. Decisions below are provisional design recommendations.

| Pass / expert | Challenge | Recommended decision / qualification |
|---|---|---|
| 01 Fashion editorial director | Dashboard cards make everything look like generic SaaS. | Editorial grid, intentional asymmetric negative space, dominant headline, restrained accents. Compare time-to-task with traditional dashboard. |
| 02 Runway model | The model's portfolio must never be reduced to decorative thumbnails. | Full-bleed portfolio mode, consent and image rights, show crop alternatives; avoid appearance ranking. |
| 03 Modeling agency booker | A pretty book that hides availability is commercially useless. | Separate casting view: availability, location region, portfolio and booking workflow. Verify task completion. |
| 04 Fashion photographer | Cropping and color are part of the artwork. | Store focal region, crop constraints and aspect ratio; test responsive art direction. |
| 05 Luxury brand art director | Gold everywhere cheapens the luxury aesthetic. | Reserve warm sun accent for entry; use paper white, ink and muted botanical green for workspace. |
| 06 Exhibition/architecture designer | Spatial relationships convey complex dependencies. | Thin connectors and hierarchy in desktop; collapse to vertically ordered zones on phone. |
| 07 Information designer | High density without hierarchy is overload. | Distinguish observation, evidence, unknown and actions with explicit typography; progressive disclosure. |
| 08 HCI researcher | Blank launch is elegant but undiscoverable. | Single accessible sun button with name, focus ring, clear expanded state; test first-tap discovery. |
| 09 Android interaction designer | Four quadrants squeezed onto a phone are unusable. | Single-column sequential quadrants, accessible tab rail, 44 CSS px target design goal. |
| 10 Accessibility specialist | Low contrast and motion can exclude users. | WCAG 2.2 AA target, reduced motion, keyboard and screen-reader tests; no compliance claim before audit. |
| 11 Design systems engineer | Style cannot be a global CSS preset. | Versioned tokens, layout grammar, semantic component contracts, visual target reuse A217/A122. |
| 12 Preference scientist | Taste depends on task and context. | Record stimulus IDs, alternatives, variable, context, decision, uncertainty and timestamp; no forced choice. |
| 13 Psychometrician | Click count is not confidence. | Separate n, coverage, held-out accuracy, predictive uncertainty and repeat consistency; avoid confident inference from correlated stimuli. |
| 14 Experimental designer | A/B samples change multiple variables at once. | Controlled pairs and randomized order; occasional repeat and holdout; learn interactions after main effects. |
| 15 Market researcher | Founder taste does not equal customer value. | Separate evidence store and cohort context; define outcome metrics and sampling limits. |
| 16 Conversion specialist | One optimized metric can damage trust. | Measure task success and accessibility alongside conversions; prohibit misleading tactics. |
| 17 Systems architect | SUN could replicate the entire Brain2 stack. | Reuse shared owners; provider passports via A009, typed interfaces, explicit unavailable states. |
| 18 Search engineer | Archaeology via names misses actual implementations. | Expand by aliases, dependencies, source and test receipts; stop only under Double Delta protocol. |
| 19 Computational mathematician | Gyroscope must not override constraints. | Hard constraints filter first; Pareto ranking of soft objectives, explicit owner conflict resolution. |
| 20 Graph engineer | Cycles and unresolved obligations break scaffolding. | Typed edges, dependency validation, stable IDs, backward obligations and forward evidence reconciliation. |
| 21 Simulator engineer | A visually plausible preview is not executable simulation. | Execute bounded candidates against versioned acceptance tests; distinguish mock and native runs. |
| 22 Codefactory engineer | Code generation can invalidate existing reusable components. | Resolve capability first, build missing socket only, record provenance and regression suite. |
| 23 Browser/runtime engineer | Thousands of iframes exhaust memory. | Manifest/index separated from assets, single active frame, budgeted prefetch and intra-page virtualization. |
| 24 Security engineer | Imported HTML/ZIP is untrusted. | Strict archive validation, separate preview origin/policy, no script privileges; approved brief remains governing authority. |
| 25 Database engineer | LocalStorage alone cannot guarantee durable memory. | Event ledger, transactional state, replay, versioned preference and site snapshots; integrate Live Database/A008. |
| 26 Incremental compilation engineer | Full rebuild for tiny edits wastes computation. | Dependency impact closure, content hashes, candidate diffs, scoped tests, rollback. A119/A209/A220. |
| 27 QA/independent verifier | Synthetic scores can hide missing integration. | Separate historical receipts, fresh tests and unknowns; promote only exact tested revisions. |
| 28 Product director | Too much engineering leaks into the creative surface. | Three experience modes: create, calibrate, play; deeper diagnostics only on demand. Track actual user task success. |

## Disagreements
Editorial director wants maximum whitespace; information designer wants dense information. Resolution: calibrated density by mode; do not use a single global density. Art director wants unrestricted imagery; accessibility and mobile experts impose readable labels, cropping controls and budgets. Model and market expert insist user dignity and rights remain hard constraints. Founder preference can choose among compliant alternatives; conversion data is not a command. Runtime engineer favors static default; interactive packages require a future permissioned runtime, not privileged arbitrary HTML.

## Public technical references
- WCAG 2.2: https://www.w3.org/TR/WCAG22/
- MDN iframe isolation and memory: https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/iframe

## Verification status
Local prototype tests are in test-results.txt. Browser run blocked by environment policy; browser-results.txt preserves failure. No real market study, actual specialist consultation, native engine test, independent agent verification, or physical Android run was completed. The 1000-page test is synthetic and tiny; no general workload speed claim.
