# Downloading data files

Use `science acquire` for data files on every route. Do not write a download script
or loop over `curl`. It continues dropped files, spaces its requests to each host,
records each file's digest and keeps a list of what is still missing. It can compare a
file with the source's digest only where the plan gives `expected`.

A download is not permission to open a file. Fetch only files that the approved
read list or handoff names. On a shared world the grant must cover acquiring them.
Do the unit check first and the recheck just before opening them. Text of papers
follows `../research-paper/SKILL.md` instead.

## Steps

1. Get a plan. Quarry lists a record's files, with sizes where the provider gives
   them, and writes a plan for the ones you select or for a provider query:

   ```sh
   quarry files geo:GSE12345 --file '*matrix*'
   quarry files geo:GSE12345 --file '*matrix*' --plan > plan.json
   quarry plan silso --parameters params.json > plan.json
   ```

   For files Quarry does not cover, write the plan yourself. Every URL must be
   HTTPS. Add `expected` where the source publishes a SHA-256:

   ```json
   {"title": "Example cohort", "locator": "url:https://example.org/cohort",
    "resources": [
      {"name": "matrix.txt.gz", "url": "https://example.org/cohort/matrix.txt.gz",
       "expected": "sha256:0000000000000000000000000000000000000000000000000000000000000000"},
      {"name": "samples.txt", "url": "https://example.org/cohort/samples.txt"}]}
   ```

2. Start the set, check it, and resume it if anything is left:

   ```sh
   science acquire start --plan plan.json
   science acquire status --set TOKEN --files
   science acquire resume --set TOKEN
   ```

   `start` prints the set's token first. Keep the token in the task's batch account so
   that another session can resume the set.

3. To work on the files outside a world, export them. Do not export a set you will
   seal for a Confirm: that leaves a readable copy of the test inputs before the spec.

   ```sh
   science acquire export --set TOKEN --to DIR
   ```

## What to watch

- **Limits are fixed at `start`.** By default a file over 64 MiB fails, and so does one
  that takes the set past 4 GiB. Compare the listed sizes and pass
  `--max-response-bytes` and `--max-total-bytes`. A size shown as `-` is unknown, so
  leave room. To raise a limit, start a new set.
- **`start` and `resume` exit 0 even when files failed.** Read `status --files` after
  each. The set is complete when `failed`, `pending` and `active` are all 0 and there
  is no `expansion` entry. That entry means a `quarry plan` response may still name
  files the set has not found. Resume when its state is `recoverable`. If it hit the
  request limit, start a new set with a higher `--max-requests`. For any other state,
  see Traversal acquisitions in Science's command reference. Resume does not fetch
  finished files again.
- **`export` needs no seal and writes nothing to a world.** `DIR` must be new, with an
  existing parent, outside the folders Science manages. Put it where the task keeps
  its data. An incomplete set is refused unless you add `--allow-missing`. If you do,
  record what the result lists under `missing`, and any `unexpanded` count: those
  responses may name files that `missing` does not list.
- **Seal only what a world should keep.** `acquire-seal` accepts the set as a dataset
  and leaves a permanent record. On a shared world it needs the grant.

The `science` lines need a configuration, from `SCIENCE_CONFIG` or `--config`. If
`science` or `quarry` is missing or unconfigured, report the gap to the person rather
than falling back to a script of your own.
