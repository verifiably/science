# Reference files

Type: guide; document types 1. Keep articles and supplements in Lit’s shared
private store. Science workspaces keep citations and reading notes. Use a
workspace reference root for books and other material Lit does not accept.

## Articles and supplements

Run `tasks resolve lit --json` and open `docs/papers.md` under the registered
Lit root. Follow **Locate Lit** there to define `lit_paper` with the shared
configuration. A bare `lit` may run a different program.

1. Check each part offline with `lit_paper get "$id" --part "$part" --json`.
   Use a prefixed identifier such as `doi:10.1371/journal.pmed.1001453` and
   a part such as `article` or `Text S1`. Check the part’s status even on
   exit 0. A held article says nothing about its supplements.
2. For a held part, read the verified file directly. Keep its bytes and
   private path out of project records. For a gap, check other verified
   identifiers before requesting another copy. Follow Lit’s guide for
   permitted retrieval and import. Include all checked identifiers for
   the same version on each import and check the resulting links.
3. Follow **Cite the part read** in Lit’s guide. Record the public identifier,
   revision when known, exact part, full file digest and page or section.
   Check all confirmed identifiers together with
   `science record` (for example, `science record --doi "$doi" --pmid "$pmid"`).
   A match on one identifier can hide a conflict on another. Include the
   verified Science `source:` address when available. Mark an absent or
   conflicting match unresolved.

## Other reference material

1. Choose and document a reference root for the workspace. Use storage outside
   the checkout or an ignored directory such as `data/references/`. Each
   workspace decides whether to share its copies across hosts.
2. Set `reference_file` to the path for the preserved copy. If it is inside
   the workspace checkout, confirm it is ignored with
   `git check-ignore -- "$reference_file"`. Copy the original bytes to that
   path. Use a fresh path for each new version and keep the cited copy available.
   Compute the SHA-256 with `sha256sum < "$reference_file"`.
   Use the 64 lowercase hex digits from the output.
3. Find the [Science source](commands.md#scientific-command-contracts) for the
   work or version consulted. Pass every confirmed identifier in one
   `science record` call, for example `science record --isbn "$isbn"` for a
   book. Check the edition. If no source matches and you are authorized to
   create one, use `science source` with the publisher’s title and the same
   confirmed identifiers.
4. Put both values in the reading record. The source is the `source:<64 hex>`
   address from Science. The content pin is `sha256:<64 hex>` from the file.
   Record the representation and where it came from to help people find a
   copy.

## Reading notes

`/science:research-paper` already records the source and representation digest
in its reading note. Its retrieval and source creation rules still apply.
Each article, supplement or corrected copy needs its own digest even when
they share a source. For extracted text or an abstract, preserve and hash
the exact representation you read. Use the workspace procedure above for
formats Lit does not take. A source assertion also carries both citation
values when the reading supports an attributed statement about an existing
proposition.

## Find and verify a cited copy

For a Lit part, repeat the offline lookup with one exact part and the 64 hex
digits of the cited digest, without the `sha256:` prefix.

```sh
lit_paper get "$id" --part "$part" --sha256 "$digest" --json
```

Use the returned path only for a `held` result. For other material, use the
digest to locate a candidate under the workspace’s reference root. A
simple layout is `<digest>/<original filename>`, where `<digest>` is the 64 hex
digits. An existing named-file layout can use an index mapping digests to
relative paths. Update the lookup when files move or rebuild it by hashing the
files. Keep the citation as written, including when a source address later
resolves through a `source-correct` redirect.

Before opening the file, set `candidate` to the resolved file path and
`cited_digest` to the recorded `sha256:<64 hex>`. If the reading note gives
just the 64 hex digits in its `sha256` field, prepend `sha256:`. This check
prints the path on a match and fails for an unavailable or mismatched copy.

```sh
(
  if [ ! -f "$candidate" ]; then
    printf 'Reference copy unavailable: %s\n' "$candidate" >&2
    exit 1
  fi
  checksum=$(sha256sum < "$candidate") || exit 1
  if [ "sha256:${checksum%% *}" != "$cited_digest" ]; then
    printf 'Reference digest mismatch: %s\n' "$candidate" >&2
    exit 1
  fi
  printf '%s\n' "$candidate"
)
```

If the copy is missing, check any replacement you obtain against the same
digest. Use a new citation if you consult different bytes. Holding a reference
this way leaves it outside Science's empirical dataset admission.
