# From design to review

These are subcommands of `python3 <skill-directory>/scripts/figma.py`. Keep the original source selection for each read. For remote imports include `--source remote --input <private-response>`. Offline commands have no source option.

## Selection and evidence

- `tree '<url>' --match slice --save tree.json` lists up to 60 matches and saves the full observed tree. `sliceAudit` translates visible bounding boxes up the ancestor chain and checks siblings at each level. `alternatives` lists equal-size parents or matching siblings. Inspect the closest isolated layer first. `intersections` can include intended artwork. Rotation, masks, opacity, clipping, effects and hidden instance descendants require visual review. Missing bounds reduce coverage.
- `collect '<component-url>' --out capture` saves a new directory with a manifest and preview. Trace downloaded candidates to layers in `designReference`. `styles.variables` preserves available definitions. `fonts` parses Font records. CSS hex colors and gradients are hints from reference text. Null variables mean unavailable. Missing hints do not prove that a style is absent.
- `asset icon.svg` or `asset icon.png --bytes 1234` checks headers, length, digest and available geometry. `alpha icon.png` returns visible bounds [left,top,right,bottom) and transparent margins [left,top,right,bottom]. Check intended padding and effects. Never silently trim. Check SVG features and external dependencies before use. Do not open untrusted active content.

## Update and implement

- `tree '<url>' --since tree.json --save next.json` or `diff old/manifest.json new/manifest.json` returns changed fields and `refresh` node IDs. Match source, key, root and capture kind. Verify document and revision independently. Re-read changed visible frames, their relevant ancestors and dependencies. Skip unchanged bytes only when digests match. Retire removed mappings after checking references. An unchanged tree cannot detect style-only, content or pixel changes. Recollect critical states before sign-off.
- `handoff capture/manifest.json --platform android --width 360` uses the supplied logical width of the selected frame. Options are android (dp), ios (pt) and web (CSS px). Confirm width and design density before using. Output is parent-relative geometry, original font information and color hints. Convert eight-digit CSS RGBA to Android ARGB only for verified CSS values. Resolve fonts, scaling, constraints and safe areas per target project.
- Read supplied prototype and technical documents. Separate visual design, behavior and implementation constraints. Resolve conflicts with the user before implementing affected behavior. Map each state, action, data source and failure case to a design node or document reference. Mark missing states. Inspect project rules, design system and existing widgets. Reuse matching assets and components. Implement only within the requested scope, with actual text, native layouts and accessible interactions.

## Acceptance

- Align the same viewport, safe areas, content, theme, fonts, language and scale. Run `compare design.png actual.png --tolerance 0 --out review.html`. Open the offline report to overlay images or highlight differences. Transparent pixels use premultiplied RGB and alpha. The per-channel threshold is 0–255. The report ignores embedded color profiles and preserves no original metadata. Reject mismatched dimensions, do not rescale to improve the score. Inspect differences and rerun after fixes.
- Report evidence for developers (changed files, tests, build, missing dependencies), designers (node, revision, density, assets, captures, diff regions) and product reviewers (states, actions, edge cases, unresolved decisions). Record each as verified, pending or blocked with evidence. Pixel equality alone cannot validate behavior. Never approve on someone's behalf.
