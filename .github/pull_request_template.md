## What and why

<!-- What changes, and the problem or requirement it answers (SRS/design IDs, IMP or F numbers). -->

## Area

<!-- ai, backend, frontend, ui-ux, data, security, docs, infra. Add the matching labels. -->

## How it was tested

<!-- Commands run and their results (tests, 90-verify, evaluation scripts). Say what was not tested. -->

## Screenshots (UI changes)

<!-- Before and after, light and dark where relevant. Delete if no UI change. -->

## Risks and rollback

<!-- What could break, who notices, and how to undo it (revert this PR, a setting, a migration downgrade). -->

## Docs and decisions

<!-- FOUNDATION_NOTES IMP/F entries, CLAUDE.md, evaluation docs. Mark design additions as proposed. -->

## Checklist

- [ ] Branch is `type/area-short-description`; commits are conventional (`feat(ai): …`)
- [ ] Relevant tests pass locally; 90-verify passes for backend changes
- [ ] No secrets, `.env`, `data/`, `.setup-reports/` or database files
- [ ] Real loading, empty and error states; no mock data presented as real
- [ ] Docs and IMP entries updated where a decision was made
- [ ] Labelled `needs-owner-review` if it has a migration, security/RLS/masking change or a design-decision change
