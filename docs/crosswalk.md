# Offline gene and protein crosswalks

Type: data model; document types 1. The workflow library
`science_crosswalk` maps human gene identifiers to HGNC ids and human protein
identifiers to UniProt identities, from held HGNC and UniProtKB release files, with
no network access and no dependence on Science at run time. The gene tier is the
held source package H, the gene crosswalk G and the approved vocabulary V. The
protein tier is the held UniProt package U, the protein crosswalk P with its
protein-gene links, and the deletion lists D, read only by a separate explanation
job. Both tiers write the same mapping record.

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
a collection is refused, because its spelling is lost. `GENE_FILES`, `APPROVED_NAME`,
`PROTEIN_FILES`, `MAPPING_NAME` and `EXPLAINED_NAME` name the products a rule
declares as outputs.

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

A UniProtKB release is the one pin that needs this form. Snakemake reads `2026_04`
as the number 202604, so a protein or deletion job bound with a bare release is
refused, and the binding is written:

```sh
--config "uniprot_release= '2026_04' "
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

## The held UniProt packages U and D

U and D are two datasets of one UniProtKB release, each with its retrieval evidence
and a manifest of schema `science-crosswalk/uniprot-source/1`:

| Package | Role | File | Scope |
| --- | --- | --- | --- |
| U, under `uniprot/` | `idmapping` | The human long-form idmapping file, gzip as published | `taxon:9606` |
| U | `secondary` | `sec_ac.txt`, every secondary accession with its primaries | global |
| U | `reldate` | `reldate.txt`, UniProt's statement of the release and its date | global |
| U | `metalink` | The idmapping directory's `RELEASE.metalink`, which lists each file's size and MD5 | global |
| D, under `deletions/` | `deleted-swissprot` | `delac_sp.txt` | global |
| D | `deleted-trembl` | `delac_tr.txt.gz`, gzip as published | global |

Each manifest entry gives the role, path, source URL, release, scope, format
revision, compression, byte count and sha256 of the original bytes, and the path and
sha256 of its evidence. `write_uniprot_manifest(root, package, release, entries)`
writes `<package>/source.json` over files already in place and returns the resource
names and the dataset address. `read_uniprot(root)` and `read_deletions(root)` verify
every listed byte and refuse a file under the package directory that the manifest
does not list.

A title or a moving URL cannot pin a release, so U carries UniProt's own evidence.
`read_uniprot` requires `reldate.txt` and the metalink to name the manifest's
release, and the metalink to list the idmapping file with the size and MD5 the held
file has. `sec_ac.txt` states only a date, so its header must name that list and
the date `reldate.txt` gives the release. `read_deletions` requires each list's
header to name the list of its role and the manifest's release. Both functions read
only the headers, and `write_uniprot_manifest` reads the package back through them,
so a package whose list is another file or of another release is refused before it
is held. The records of a list are checked when it is read: the secondary list by
the build, a deletion list by the scan.

## Building P

`build_proteins(inputs, out, uniprot_dataset=…, uniprot_release=…, gene_crosswalk=…)`
reads U and the three files of G staged under `inputs`, where nothing else may be
staged, and writes four files under `out`:

| File | Content |
| --- | --- |
| `proteins/manifest.json` | Schema `science-crosswalk/proteins/1`, rules version, both input addresses, U's manifest digest and file entries, the address, manifest digest, dates and registry fingerprint of G, the release and its date, the coverage, the refs registry version, fingerprint and protein scheme records, the `hgnc`, `uniprot` and `uniprot.isoform` vocabulary declarations, the builder and dependency versions, the counts, and the digest and record count of the three tables |
| `proteins/rows.jsonl` | One row per UniProt identity, sorted by id: `primary` (an entry of the human idmapping file, with its entry name), `isoform` (an isoform accession the file lists, with its `parent`) or `secondary` (a secondary accession with every primary the list gives it, each scoped `human-index` or `outside-human-index`). A primary or isoform row carries its Ensembl protein and RefSeq protein keys, each with the idmapping records that state it |
| `proteins/links.jsonl` | One row per protein and HGNC entry that either authority links, sorted by the pair: the gene's status, symbol and source record as G holds them, the idmapping records where UniProt states the link, and the record and position in `uniprot_ids` where HGNC states it. A link only one authority states has an empty list for the other |
| `proteins/exclusions.jsonl` | Every assertion that could not be indexed or linked, with its source position, owner and reason: `cross-reference-outside-grammar`, `gene-endpoint-outside-grammar`, `gene-endpoint-unknown`, `protein-endpoint-outside-grammar`, `protein-endpoint-secondary`, `protein-endpoint-unknown` |

The human idmapping file is the positive population. Every accession in its first
column becomes a primary row, or an isoform row under a primary that is there; no
suffix is generated, and an absent row says nothing about another species. An
entry's records need not be contiguous. Only the `Ensembl_PRO`, `RefSeq` and `HGNC`
identifier types are read; the rest are counted by type. A RefSeq or Ensembl value
of a class the protein tier does not take, such as `XP_…`, is counted as
`out_of_tier` and not listed.

All pairs of the secondary list are grouped by their secondary accession before any
human filter. A group with no primary in the population is counted and left out. A
group with one keeps every primary it names: a primary outside the population is
evidence of that relation only, with no row, taxon or gene link of its own.

The build stops, before writing, on a pin that does not match the staged files, a
staged file no pinned package lists, an accession or kept secondary outside the refs
grammar, an entry without exactly one entry name and one taxon 9606, an isoform
without its entry or with an entry name of its own, a secondary accession that is
also an entry, a kept secondary whose primary is itself a kept secondary, a secondary
list of another date, or a source record the counts do not account for. Isoform accessions are checked against the pinned `uniprot.isoform`
grammar, so a registry that rejects a listed isoform blocks the build.

P records the exact G it was built against. A new U changes neither G nor V. The
same inputs give the same bytes under one set of installed packages, as for G.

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

`load_proteins(root, expected=…)` does the same for P and returns an immutable
`ProteinIndex`: beyond the address, manifest, digests, counts, order and spelling, it
checks each row's kind and what a row of that kind may carry, every isoform's parent,
every secondary's targets and their scopes, both endpoints of every link, that one
gene endpoint is recorded one way throughout, and that every exclusion is still
excluded for its reason. `check_gene_endpoints(proteins, genes)` compares the link
endpoints with a loaded G and refuses any G but the one P was built against.

`resolve(index, taxon, tier, prefix, local, version_rule)` is pure: it reads only
the index. It requires taxon 9606, the tier of the index it is given (`gene` for a
`GeneIndex`, `protein` for a `ProteinIndex`), the canonical spelling of the key and
the rule its scheme requires in that tier.

| Tier | Key | Rule | Notes |
| --- | --- | --- | --- |
| gene | `hgnc:<n>`, `ncbigene:<n>` | `literal` | Positive integers without leading zeros. NCBI Gene lookup uses only HGNC's own cross-reference |
| gene | `hgnc.symbol:<symbol>` | `literal` | Exact and case-sensitive, over current, previous, alias and withdrawn symbols |
| gene | `ensembl:ENSG…` | `gene-stable` | Eleven digits and an optional positive version. The base is searched; the full key and the collapsed version are kept |
| protein | `uniprot:<accession>` | `literal` | A primary entry, or a secondary accession |
| protein | `uniprot.isoform:<accession>-<n>` | `literal` | An isoform the release lists. The suffix is kept, and a parent is never substituted |
| protein | `ensembl:ENSP…`, `refseq:NP_…` | `exact-version` | Found only at the spelling the release gives, version included. Other versions of the base are reported as `available`, never searched |

A request outside this contract raises `Refusal` with one of the codes `taxon`,
`tier`, `tier-unavailable`, `unknown-rule`, `malformed-id`, `non-canonical-id`,
`unsupported-prefix`, `wrong-tier` or `version-rule`. `tier-unavailable` means the
index is of the other tier; `wrong-tier` means the key's class is not one the tier
takes, such as `ENST…` or `NM_…`, even where refs accepts its syntax. A valid gene
request has one of four outcomes:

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

A valid protein request returns a `uniprot` entry or the specific `uniprot.isoform`,
at U's release:

| Outcome | When | Reasons |
| --- | --- | --- |
| `resolved` | One primary entry (`match` `exact`), one listed isoform (`isoform`, also when an Ensembl or RefSeq key names it), or a secondary accession with exactly one primary across its whole group (`secondary`, status `secondary`, the primary selected) | none |
| `ambiguous` | An Ensembl or RefSeq key on several identities, an isoform beside its own parent included, or a secondary accession with several primaries, one outside the human index included | `multiple-identities`, `several-primaries` |
| `not-found` | No hit | `deletion-not-consulted` (a bare accession), `unknown-isoform`, `version-mismatch` (with `available`), `no-uniprot-link` |

The lookup never reads the deletion lists, so a missed bare accession is an
incomplete answer: only the [explanation job](#explaining-missed-accessions) tells a
deleted accession from one that is merely absent. A candidate of a secondary
accession has status `primary` or `outside-human-index`.

## Protein-gene links

`links(index, taxon, protein_reference)` takes a `{"id": …, "release": …}` reference
to a primary entry or a listed isoform at the crosswalk's release, and returns the
evidenced `pairs`, their `cardinality` and the `gene` they select. A link is a
relation, never a choice of identity.

| Cardinality | When | `gene` and `reasons` |
| --- | --- | --- |
| `one` | One link to an approved entry | The gene |
| `one` | One link to a retired entry | No gene, `retired-gene-endpoint`. No successor is substituted |
| `ambiguous` | Several links | No gene, `several-genes` |
| `none` | A primary with no link | No gene, `no-direct-link` |
| `none` | An isoform with no link of its own | No gene, `parent-not-expanded`, and its `parent` as metadata. A parent's link is never given to an isoform |

Each pair names its gene reference at G's release, the gene's status and symbol, the
`sources` that state it (`hgnc`, `uniprot` or both) and the evidence from each. A
secondary accession, a missed accession, another release or another taxon raises
`Refusal` (`not-active`, `reference-release`, `malformed-reference`, `taxon`).

## What a workflow may use

The lookup returns the same evidence under every policy. `decide(part, policy)`
says separately whether a job may use it. `Policy()` is strict: an unshadowed,
exact match with no version collapse.

| Policy field | Parameter value | Effect |
| --- | --- | --- |
| `allow` | comma list from `exact`, `previous`, `alias`, `isoform` | The match types accepted |
| `versions` | comma list from `literal`, `gene-stable` | `gene-stable` accepts a key whose version was collapsed |
| `allow_current_with_shadows` | `true` or `false` | Accepts a current symbol that other approved entries held before, and records the override with the strict reason `current-symbol-shadowed` |
| `allow_single_secondary` | `true` or `false` | Accepts a secondary accession with exactly one primary, and records the override with the strict reason `secondary-accession`. It is the only way to the `secondary` match type, whatever `allow` lists |

Each permission covers its one case and enables nothing else. No permission accepts
an ambiguous, withdrawn, missing or refused value. Rejection reasons are the lookup's
own, or `<match>-not-allowed`, `version-collapse-not-allowed`,
`current-symbol-shadowed` and `secondary-accession`.

## The mapping record

`map_rows(index, table, rows, policy)` yields one line per source occurrence, in
source order, duplicates included. A `Table` declares the source dataset and
resource, its `tier` (`gene` by default), a key `Column` and, in the gene tier,
optionally a symbol column that must corroborate an `ncbigene` key; a `Column`
declares its name, scheme and version rule, and whether values are split on the
literal `///` (`compound`) with the spaces around it trimmed (`trim`). A column's
class is declared, never guessed from its values. A protein-tier table has one key
column, read whole, and is mapped against P; a gene-tier table against G.

Each line carries `source` (dataset, resource, row, column), `original`, `taxon`,
`tier`, `prefix`, `version_rule`, `crosswalks`, `releases`, `rules`, `policy`, the
ordered `parts`, and the disposition: `accepted`, `reasons` and `overrides`. A gene
line names G and both HGNC dates. A protein line names P and U's release, and under
`genes` the address and dates of the G that P was built against. A line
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
| `available` | Protein tier only: the spellings held for the base of an Ensembl or RefSeq key that was missed at its own version |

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
parameters only, checks the staged crosswalk and the staged input inventory against
their pinned addresses, and writes `mapping.jsonl`.

| Parameter | Required | Value |
| --- | --- | --- |
| `input_dataset` | yes | The pinned address of the input dataset |
| `tier` | no | `gene` (default) or `protein` |
| `gene_crosswalk` | gene tier | The pinned address of G. A protein job may bind it too, which joins the two: G is staged beside P and must be the G that P was built against |
| `protein_crosswalk` | protein tier | The pinned address of P. A gene job that binds it is refused |
| `input_resource` | yes | The table's staged name |
| `key_column`, `key_scheme` | yes | The key column and its scheme |
| `key_version_rule` | no | `literal` (default), `gene-stable`, which an `ensembl` gene column must declare, or `exact-version`, which an `ensembl` or `refseq` protein column must declare |
| `key_split`, `symbol_split` | no | `none` (default), `delimiter` or `delimiter-trimmed`; gene tier only |
| `row_column` | no | A column of unique row keys; rows are numbered from one without it |
| `symbol_column` | no | The corroborating symbol column of an `ncbigene` key |
| `allow`, `versions`, `allow_current_with_shadows`, `allow_single_secondary` | no | The policy; absent keys keep the strict default |

Every staged file that is not part of a pinned crosswalk counts toward the input
dataset's inventory, so a mapping job with the deletion lists staged, or with a G it
does not bind, is refused. A joined job changes no lookup: it checks the two
crosswalks against each other. The gene links of a mapped protein come from `links`.

## Explaining missed accessions

The mapper never reads D. For a valid bare UniProt accession that P does not hold it
writes `not-found` with the reason `deletion-not-consulted`. A consumer that needs
to know whether such an accession was deleted runs a second job over the mapping
record M:

1. `eligible_misses(lines)` returns the distinct missed accessions of M in order.
   When it is empty the job is not needed and must not be submitted; the job refuses
   a mapping with nothing to explain. Isoform suffixes, Ensembl and RefSeq keys,
   genes, ambiguous hits and policy rejections are never checked against D.
2. `explain_misses(inputs, out, parameters)` takes `mapping.jsonl` and the D package
   staged under `inputs`, and nothing else, with the string parameters
   `mapping_dataset`, `deletions_dataset` and `uniprot_release`. The release must be
   D's and the one every protein line of M was read at.
3. It reads each list once, in blocks, checking every line against the registry's
   `uniprot` pattern and keeping only where the missed accessions stand. Both lists
   are finished before anything is written; a list that is missing, damaged or of
   another release aborts the job.
4. It writes `explained/mapping.jsonl`: every line of M again, in order, with
   `explained` naming M's address, D's address and the checked release.

Only the missed accessions change. `explain(miss, checked_evidence)` is the pure
function that changes one:

| Finding | Part | Line |
| --- | --- | --- |
| Listed in either deletion list | `outcome` `withdrawn`, `status` `deleted`, reason `deleted-accession`, and the list role and record number of each place it stands as `evidence` | Rejected, `deleted-accession` |
| In neither list | `outcome` stays `not-found`, reason `absent-from-human-index-and-deletion-lists` | Rejected with that reason |

An explained part also carries `deletion`: the release and lists checked, `scope`
`global`, `taxon` null (a deletion says nothing of the species the accession had) and
the `prior` outcome and reasons. A deleted accession has no replacement. M itself is
never edited. On UniProt 2026_04 the TrEMBL list holds about 335 million accessions;
one scan took under four minutes and about 110 MB.

## Limits

- A mapping never writes or revises a claim. Using an accepted reference in a
  record is a separate authored act that names the original value, the crosswalk
  address and the mapping.
- A cross-reference in HGNC establishes no Ensembl or NCBI release. Those keys are
  lookup evidence and are not exported as released references.
- No retired NCBI Gene ID is inferred, and no Ensembl version is treated as
  equivalent to another: a collapsed version is recorded, not reconciled.
- The crosswalk answers for the release pair it was built from. A newer release is
  a new H, a new G and new explicit pins; the old ones stay replayable. The same
  holds for U, D and P, and P names the G it was built against.
- A UniProt identity is not a gene and not an Ensembl protein. A protein-gene link
  is a relation two authorities may state differently; a secondary accession's
  primary outside the human index has no taxon here; and a missing human row
  establishes no species.
- A cross-reference in UniProt establishes no Ensembl or RefSeq release. Those keys
  are lookup evidence, found only at the spelling the release gives.
