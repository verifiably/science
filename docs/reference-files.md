# Reference files

Type: guide; document types 1. Keep the exact copies of articles, books,
supplements and other reference material a Science workspace consults. The
workspace owns the copies and chooses their storage, access and retention.

## Keep and cite a copy

1. Choose and document a reference root for the workspace. Use storage outside
   the checkout or an ignored directory such as `data/references/`. Each
   workspace decides whether to share its copies across hosts.
2. Set `reference_file` to the path for the preserved copy. If it is inside
   the workspace checkout, confirm it is ignored with
   `git check-ignore -- "$reference_file"`. Copy the original bytes to that
   path. Use a fresh path for each new version and keep the cited copy available.
   Compute the SHA-256 with `sha256sum < "$reference_file"`.
   Use the 64 lowercase hex digits from the output. If you read a different
   representation, such as extracted text or an abstract, preserve and hash the
   exact bytes you read and record which representation it was.
3. Find the [Science source](commands.md#scientific-command-contracts) for the
   work or version consulted. Pass every confirmed identifier in one
   `science record` call, for example `science record --doi "$doi" --pmid "$pmid"`
   when you know both. Check that the matching source describes the version
   used. If no source matches, use `science source` with the title and the same
   confirmed identifiers.
4. Put both values in the reading record. The source is the `source:<64 hex>`
   address from Science. The content pin is `sha256:<64 hex>` from the file.
   Article, supplement and corrected copies can share a source address while
   each citation names its own file digest. Record the representation and where
   it came from to help people find a copy.

`/science:research-paper` already records the source and representation digest
in its reading note. Retain the bytes separately in the workspace when they
need to be revisited. A source assertion also carries both citation values when
the reading supports an attributed statement about an existing proposition.

## Find and verify a cited copy

Use the digest to locate a candidate under the workspace's reference root. A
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
