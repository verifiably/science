# Offline gene crosswalk

Type: data model; document types 1. The workflow library
`science_crosswalk` maps human gene identifiers to HGNC ids from held HGNC release
files, with no network access and no dependence on Science at run time. It covers
the gene tier: the held source package H, the gene crosswalk G, the approved
vocabulary V and the mapping record. The protein tier is not built yet; a `protein`
lookup is refused as `tier-unavailable`.

## Installing it in a workflow

The library lives under `python/crosswalk/` as its own distribution,
`verifiably-science-crosswalk`, and imports only the standard library and `refs`.
Science never imports it; the Science environment installs it as a development
dependency so the suite under `python/tests/crosswalk/` can test it.

A workflow that calls it runs in a locked workflow project (see
[workflow environments](commands.md#workflow-environments-derive-run-verify)).
`just crosswalk-wheels <dir>` builds three wheels into `<dir>`: the library, and the
refs and nodes checkouts it runs on. Each printed line gives a wheel's sha256 and
the commit it was built from. The workflow project pins the wheels by path and
sha256 in its `uv.lock` and keeps the files. The recipe refuses a checkout with
uncommitted changes and a refs checkout whose package copy of the registry is
stale.

Every function a workflow rule calls takes its pins as explicit arguments and
raises `CrosswalkError` (a `code`, a `detail`, and the `table`, `key` and source
`positions` at fault) when a pin, a file or a parameter is wrong. A job that
raises has written nothing.

A Snakemake rule gets its bindings from `--config KEY=VALUE`, which Snakemake reads
as scalars. `string_parameters(config)` returns them as strings: `True`, `False` and
an empty value go back to those spellings, and a value Snakemake read as a number or
a collection is refused, because its spelling is lost. `GENE_FILES`, `APPROVED_NAME`
and `MAPPING_NAME` name the products a rule declares as outputs.

A value that stays a string can still differ from the one bound, and the library
cannot tell. Snakemake 9.27.2 strips quotation marks from both ends of a value and
then reads the rest as YAML, so `Symbol #2` arrives as `Symbol`, with or without
quotes directly around it. Dataset addresses, dates, schemes, rules and policy
values never have a spelling this changes. A column, resource or output name can:
spaces or quotation marks at either end, ` #` and what follows, and a leading `!`,
`&` or `---` are among the things lost without a sign.

To bind such a name, or one Snakemake would read as a number or a collection, put it
in single quotes with a space outside each, and double any single quote inside it:

```sh
--config "key_column= 'Symbol #2' "
```

The spaces keep the quotes from being stripped, and YAML then returns the text
between them. This carries any text without a line break into a job that runs in the
main Snakemake process, as `science derive` and `--force-use-threads` run it. Each
mapping line's `source` names the resource and column that were read.

## The held source package H

H is one dataset holding an HGNC release pair, its retrieval evidence and a
manifest:

| Path | Content |
| --- | --- |
| `hgnc/<complete set>.tsv` | HGNC's complete set at one archive date |
| `hgnc/<withdrawn>.tsv` | HGNC's withdrawn file at a date no later than the complete set's |
| `hgnc/evidence/…` | One retrieval record per file, as acquired |
| `hgnc/source.json` | Schema `science-crosswalk/source/1`: for each file its role (`complete` or `withdrawn`), path, source URL, archive date, scope `taxon:9606`, format, byte count and sha256, and the path and sha256 of its evidence |

`write_source_manifest(root, entries)` writes the manifest over files already in
place and returns the resource names and the dataset address. `read_source(root)`
verifies every listed byte and refuses a file under `hgnc/` that the manifest does
not list. The two dates are the releases a build must be given: HGNC publishes the
two files on different days, and the withdrawn file's own date is kept on all
historical evidence.

## Building G and V

`build_genes(inputs, out, hgnc_dataset=…, hgnc_release=…, withdrawn_date=…)` reads H
staged under `inputs`, where nothing else may be staged, and writes three files
under `out`:

| File | Content |
| --- | --- |
| `genes/manifest.json` | Schema `science-crosswalk/genes/1`, rules version, the H address and file digests, both dates, the refs registry version, fingerprint and gene scheme records, the `hgnc` vocabulary declaration, the builder and dependency versions, the reconciliation checks and counts, and the digest and record count of the two tables |
| `genes/rows.jsonl` | One row per HGNC entry, approved or retired, sorted by id: status (`approved`, `withdrawn`, `merged`, `split`), symbol, previous and alias symbols, Ensembl gene and NCBI Gene cross-references, any collapsed Ensembl version, the raw UniProt string, direct replacements and the source record |
| `genes/exclusions.jsonl` | Every label or cross-reference left out of the index, with its source position and reason (`label-outside-grammar`, `cross-reference-outside-tier`) |

The build stops, before writing, on a pin that does not match the staged files, a
staged file H does not list, a withdrawn date after the complete set's, an id in
both files, an entry without a symbol, a status it does not know, a replacement that
is missing, misreported or cyclic, or an entry the two files do not account for. A
merged entry has one successor and a split entry at least two; a successor HGNC
lists twice in the same words counts once and is tallied in the manifest. UniProt
strings are kept as raw evidence and are not checked against the protein grammar.

All three files are canonical JSON (sorted keys, no insignificant space, LF), so the
same inputs give the same bytes and the same dataset address under one set of
installed packages. The builder record holds the versions of the library, refs and
nodes, so a G address is specific to the pinned wheel set: the same rows built
beside another nodes version have another address. Build a production G only from
the datasets lock, which pins the three wheels by sha256; the versions in the record
do not tell two builds of one version apart.

`project_approved(inputs, out, gene_crosswalk=…)` loads G, refusing any other file
staged beside it, and writes V: every approved id, one `hgnc:<n>` per line in code
point order. V is a single-resource vocabulary that Science's snapshot reader can
bind a sort to. It identifies the set, not the release: keep G and the producing run
for provenance.

## Loading and looking up

`load_genes(root, expected=…)` repeats every structural check before it returns an
immutable `GeneIndex`: the dataset address, schema, rules version, digests, counts,
sort order, canonical spelling, release agreement, statuses, cardinalities,
replacements and cycles, and that every excluded spelling still fails to parse. A
missing or mistyped manifest value that these checks read is refused by its place,
such as `counts.rows`; the rest of the manifest, such as the builder record, is
covered by the address alone. It compares the manifest's gene scheme records with
the loaded refs registry and refuses a difference; a registry that differs elsewhere
loads, and the index keeps both fingerprints.

`resolve(index, taxon, tier, prefix, local, version_rule)` is pure: it reads only
the index. It requires taxon 9606, tier `gene`, the canonical spelling of the key
and the rule its scheme requires.

| Key | Rule | Notes |
| --- | --- | --- |
| `hgnc:<n>`, `ncbigene:<n>` | `literal` | Positive integers without leading zeros. NCBI Gene lookup uses only HGNC's own cross-reference |
| `hgnc.symbol:<symbol>` | `literal` | Exact and case-sensitive, over current, previous, alias and withdrawn symbols |
| `ensembl:ENSG…` | `gene-stable` | Eleven digits and an optional positive version. The base is searched; the full key and the collapsed version are kept |

A request outside this contract raises `Refusal` with one of the codes `taxon`,
`tier`, `tier-unavailable`, `unknown-rule`, `malformed-id`, `non-canonical-id`,
`unsupported-prefix`, `wrong-tier` or `version-rule`. A valid request has one of
four outcomes:

| Outcome | When | Reasons |
| --- | --- | --- |
| `resolved` | One approved entry, alone, or with retired hits that all merged into it by single merges (`history`), or as the one current holder of a symbol that other approved entries held before (`shadowed`) | none |
| `ambiguous` | A hit that was split, retired hits that lead elsewhere, or several entries with no single current holder | `split-history`, `conflicting-history`, `multiple-identities` |
| `withdrawn` | One retired entry. Its direct replacements and merge chain are reported; no successor is substituted | `retired-entry` |
| `not-found` | No hit | `unknown-hgnc-id`, `unknown-symbol`, `no-hgnc-link` |

Only `resolved` carries a `selected` reference. Every reference has the shape
`{"id": …, "release": …}` at the complete set's release. Evidence entries name the
source file role, its record number, the row and the field, and add the withdrawn
file's date for a retired entry. `match` is `exact`, `previous` or `alias` for the
selected entry, and `retired` or `successor` for candidates reached through a
retired symbol or a split.

## What a workflow may use

The lookup returns the same evidence under every policy. `decide(part, policy)`
says separately whether a job may use it. `Policy()` is strict: an unshadowed,
exact match with no version collapse.

| Policy field | Parameter value | Effect |
| --- | --- | --- |
| `allow` | comma list from `exact`, `previous`, `alias`, `isoform` | The match types accepted |
| `versions` | comma list from `literal`, `gene-stable` | `gene-stable` accepts a key whose version was collapsed |
| `allow_current_with_shadows` | `true` or `false` | Accepts a current symbol that other approved entries held before, and records the override with the strict reason `current-symbol-shadowed` |
| `allow_single_secondary` | `true` or `false` | Reserved for the protein tier; it changes no gene decision |

No permission accepts an ambiguous, withdrawn, missing or refused value. Rejection
reasons are the lookup's own, or `<match>-not-allowed`,
`version-collapse-not-allowed` and `current-symbol-shadowed`.

## The mapping record

`map_rows(index, table, rows, policy)` yields one line per source occurrence, in
source order, duplicates included. A `Table` declares the source dataset and
resource, a key `Column` and optionally a symbol column that must corroborate an
`ncbigene` key; a `Column` declares its name, scheme and version rule, and whether
values are split on the literal `///` (`compound`) with the spaces around it
trimmed (`trim`). A column's class is declared, never guessed from its values.

Each line carries `source` (dataset, resource, row, column), `original`, `taxon`,
`tier`, `prefix`, `version_rule`, `crosswalks`, `releases`, `rules`, `policy`, the
ordered `parts`, and the disposition: `accepted`, `reasons` and `overrides`. A line
of a compound column also carries `split`: the `delimiter` and whether the spaces
around it were trimmed (`trim`). Only a line with `accepted` true permits use of its
selected reference.

A part is a lookup result with its `position` and `raw` text; a value that cannot be
looked up is a part with a `refusal` (code and detail) and no outcome. The result's
fields are:

| Part field | Content |
| --- | --- |
| `key` | The key as asked, such as `ensembl:ENSG00000109685.15` |
| `lookup` | The key searched, such as `ensembl:ENSG00000109685` |
| `operation`, `version` | `gene-stable` and the version when one was collapsed; otherwise `literal` and null |
| `outcome`, `match`, `status`, `selected`, `evidence`, `reasons` | The result, its entry and what names it. A withdrawn result has a `status` and `evidence` and no `selected` |
| `candidates` | Every entry an ambiguous key names, and the successors of a split it names. Where a merged entry it names leads is not listed |
| `shadowed` | The other approved entries that carry a current symbol as a previous or alias symbol |
| `history` | The retired entries that all merged into the selected one, each with its merge `edges` |
| `replacements` | The direct successors of a withdrawn or split entry, each once |
| `chain` | A withdrawn result's path of single merges, each step with `from`, `to` and the status of the entry it reaches |

| Field state | Line |
| --- | --- |
| One token, or the same token repeated | The token's `outcome`, judged by the policy |
| Two or more distinct tokens | `outcome` `ambiguous`, reason `multi-gene-probe`, and `candidates`: every identity any part selects, proposes or shadows, with the positions and evidence that name it. This holds when two tokens name one locus and when one is refused |
| An empty or refused part | No `outcome`, reason `incomplete-field` (for a compound column) and the refusal codes |
| An empty key field | No parts, reason `missing-key` |

Field structure is settled before any policy, so no permission accepts a compound
or incomplete field.

With a corroborating symbol column, each row gives two lines, the key's first, and
each has a `probe` object naming the key column, the line's role and the finding.
The key line is the probe's answer; the symbol line keeps its own result and
disposition as evidence and is never accepted through the Gene ID. In such a table
the row's reference is the key line's, the one whose `probe.role` is `key`. An
accepted symbol line records the symbol's own disposition only, and may select
another gene than the key line of its row, so a consumer never filters on `accepted`
alone.

| Finding | Meaning | Probe |
| --- | --- | --- |
| `gene-id-corroborated` | The Gene ID resolves and is among the approved entries the symbol names directly | Key judged by the policy |
| `symbol-absent` | The symbol field is empty (line reason `absent`) | Key judged by the policy |
| `disagreement` | The symbol names approved entries, none of them the Gene ID's | Both lines rejected, `gene-id-symbol-disagreement` |
| `uncorroborated` | The symbol names no approved entry | Both lines rejected, `symbol-not-corroborated` |
| `not-evaluated` | A compound or incomplete field, or a Gene ID that is missing or does not resolve | Both lines rejected, with `multi-gene-probe`, `incomplete-field`, `missing-gene-id` or `unresolved-gene-id` |

`write_mapping(path, lines, occurrences=…)` writes canonical JSON lines and
reconciles first: the caller's independent count of occurrences must equal the
lines, each line's parts must be numbered in order and rebuild its original text,
and every line is either accepted with no reasons or rejected with at least one.
`about_facet(index, lines)` lists the references of the accepted answers for a
`refs/about` facet, each checked against the registry at the crosswalk's release,
sorted, once each, and never empty.

`map_table(inputs, out, parameters)` is the whole job for one plain tab-separated
table: UTF-8, a header line and LF line ends. There is no CSV quoting: a double
quote is an ordinary character, and a quoted cell keeps its quotes. It takes string
parameters only, checks the staged G and the staged input inventory against their
pinned addresses, and writes `mapping.jsonl`.

| Parameter | Required | Value |
| --- | --- | --- |
| `input_dataset`, `gene_crosswalk` | yes | The two pinned dataset addresses |
| `input_resource` | yes | The table's staged name |
| `key_column`, `key_scheme` | yes | The key column and its scheme |
| `key_version_rule` | no | `literal` (default) or `gene-stable`, which an `ensembl` column must declare |
| `key_split`, `symbol_split` | no | `none` (default), `delimiter` or `delimiter-trimmed` |
| `row_column` | no | A column of unique row keys; rows are numbered from one without it |
| `symbol_column` | no | The corroborating symbol column of an `ncbigene` key |
| `allow`, `versions`, `allow_current_with_shadows`, `allow_single_secondary` | no | The policy; absent keys keep the strict default |

## Limits

- A mapping never writes or revises a claim. Using an accepted reference in a
  record is a separate authored act that names the original value, the crosswalk
  address and the mapping.
- A cross-reference in HGNC establishes no Ensembl or NCBI release. Those keys are
  lookup evidence and are not exported as released references.
- No retired NCBI Gene ID is inferred, and no Ensembl version is treated as
  equivalent to another: a collapsed version is recorded, not reconciled.
- The crosswalk answers for the release pair it was built from. A newer release is
  a new H, a new G and new explicit pins; the old ones stay replayable.
