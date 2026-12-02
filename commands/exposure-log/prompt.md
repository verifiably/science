List the exposure events recorded in every configured live corpus, oldest observation first, then by address.
`observed at` prints the time exactly as recorded: a whole UTC second, or a bare date for a look known only to its UTC day. A UTC day lists ahead of that day's timed looks; that order does not show it came first. A day look definitely preceded an instant only if the day's last second is earlier, and possibly preceded it if the day's first second is.
`subject` (a `dataset:` or `source:` address) and `proposition` (a `proposition:` address) narrow the list, and together they intersect; each matches the address as the event stores it.
`claimed` narrows it further to the events the selected project's query claims, a clause holding one `addresses` predicate that names the event; it needs a selected project (or `project` for the call) and refuses `no-current-project` without one. A selected project alone does not narrow the list. The `claimed by` row names the project at the revision read, or `any`.
Each subject prints beside its title; a subject no configured corpus holds reads `(not held)`.
A well-formed filter nothing matches is an empty list, not an error. Copies that differ between corpora refuse, naming their holders.
Use `record` with an event's address for its whole facet: the account, the bound digests and the evidence.
