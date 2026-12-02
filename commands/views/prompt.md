Run `views` to see which shared questions, hypotheses, topics and themes a project
shows. Under a selected project (or one named with `project` for this call), a view
shows when the records its query selects and the records the project's query selects
share at least one record; each row gives the shared records' count and the first few
addresses, or says the project includes a view whose query selects nothing yet. It
also names views whose query the kernel refused (`unevaluated`), inclusions whose
effect an incomplete capture cannot settle, and inclusions that have lapsed. Every row
was read at the one capture the `selection` block stamps. With nothing selected it
says so and lists every standing view, without reasons. With `of` it reads the other way: every
standing project that shows that one view, and why, and how many it examined. Report
the rows as given; a row's reason is the rule's, not a judgement of relevance.
