Run `project-claim` only with authority for the project and each addition.
Use only the project's unpinned `coord:<root>` address as `target`. Resolve a
name with `project-show --full` and check the address, world and selection.
Read the complete query and pass its revision as `expected_revision` when
the grant or verification depends on that read. Repeat `--address` for a batch
of existing world records. This neither creates nor selects a project.

One new clause claims just the missing addresses. Empty success means all
were already claimed at the read. It supplies no revision. Read every page
of the project again and check the claims and each earlier clause, including
duplicates. For events, verify `exposure-log --claimed` for this project at
that same revision. Stop on disagreement or conflict. Reconcile uncertain
writes in the original session before considering a fresh invocation.
Never remint an event to repair its claim or substitute a redirect without
authority. Use `revise` for separately authorized general edits.
