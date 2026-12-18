# Repository publication and Git safety

The project owner alone performs remote publication. Never perform `git push`
with any arguments, including force pushes, branches, tags, or ref deletion.
Never write to any remote repository, including through scripts, aliases, IDE
actions, CLI tools, MCP tools, APIs, or automation. Do not create or update
remote pull requests, releases, branches, tags, or repository content.
Do not change remote configuration to bypass this policy, or configure
automatic publication, push-on-commit behavior, or Git hooks.

Implementation, finalization, and release preparation never imply permission
to publish. Do not commit unless the project owner explicitly authorizes it.
Preserve historical master, existing branches, and unrelated worktree changes.
Do not use destructive Git cleanup, checkout, or reset operations.

# Architecture and engineering decisions

The [decision registry](../docs/internal/test-audit/approved-architecture-decisions.md)
is a mandatory source of repository constraints. Follow its owner-directed and
documented contracts, preserve decision status and provenance, and do not treat
proposals or unresolved historical records as approved decisions.
