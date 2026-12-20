# Screening articles for protected data

Use this only where the program restricts indirect exposure, or the owner asked for it
in the outline. It is costly: each article is read by someone who then cannot take
part in the analysis. Deferring an article is always allowed.

## Who may read what

1. A title clears an article only when it rules protected data out: another species, a
   tissue no reserved unit has, a named cohort that is not reserved. A methods title, a
   review, an unrelated linked deposit or a missing accession clears nothing. Take
   titles from a listing that says nothing of what the articles report: one that shows a
   summary or a result with each title is closed like the articles. A file name, authors
   or a year beside a title are no bar.
2. Defer what is uncertain, or use a separate reader. A reader needs the permission to
   name them, starts in a fresh session, and gets only the articles assigned and the
   protected list. They take no part in the analysis. The rule binds people as it binds
   models: a person who will analyse reads no uncleared article and no unchecked block.
3. The reader returns the block below. Anyone analysing the question sees only that.
4. A reader's doubt keeps the article closed. An abstract rarely lists every dataset,
   so one read at abstract level is incomplete.
5. Record each reader's own look as an `exposure-event` with the reader as `observer`.
   When an article uses a reserved cohort or an alias, name **that cohort's source**
   as a subject beside the article's, so a later search by cohort finds it. An article
   with no identifier cannot be a `source`: name the cohort's source alone, and describe
   the article in the account.
6. A newly found alias is protected from that moment, and is reported to the owner.

## The brief

Fill in and give to the reader, and nothing else.

    You are a screening reader. A research project keeps some data in reserve: the
    people doing the analysis must not see any result reported on them. Open each
    article listed and report only which data it used. What else you read must not
    leave this session. <If whoever starts the reader will analyse: Write the blocks
    and the closing line to <file>, and reply only "done".>

    Give one block per article, in this shape, and nothing else:

      id: <identifier>
      access: full text | abstract only | none   (and the route that worked)
      kind: primary analysis | method with demonstration data | review | other
      data: <one line each: name as given | accessions | number of units | where in
        the article>
      reserved match: none found | <which entry, and where> | possible, <why>
      completeness: complete | incomplete because <reason>

    Return no finding, direction, effect, conclusion, figure description or quotation
    about results, and do not characterise them ("strong", "null"). The only numbers
    are counts of units. <Any design fact the owner has allowed, named here.> For a
    review, list only the reserved and open data it names.

    Data that merely resembles a reserved entry and cannot be ruled out is "possible".

    Reserved: <each unit: names, accessions, aliases, depositing group, linked
      articles>
    Open, for naming only: <list>
    Articles: <identifiers>
    Routes, in order: <permitted routes; put no project or personal information in a
      request; do not work around a block>
    Search each text for: <accession prefixes, and the reserved names above>

    End with one line: how many articles you processed, and any fetch problem.

Check the returned blocks for results before anyone else reads them. If one carries a
result, withhold it, and record who saw it as a look of their own. The checker sees
whatever slipped through, so where everyone present will analyse, the check goes to a
second fresh session, which returns only the identifiers that pass.
