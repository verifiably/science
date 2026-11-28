Run `include` only for a shared view whose query selects nothing in the world yet —
an empty query, or a term no record references — to list it under the selected
project. A view that has a subject is placed by its query alone: `include` refuses it
(`subject-not-empty`), and the way to bring it into a project is to edit a query. It
also refuses when the subject cannot be established (`subject-unknown`): the session
does not mount every admitted corpus, or the view's query is refused. With `withdraw`
it withdraws the project's inclusion; that needs only the inclusion, so it works after
the view has gone. Asking a question never includes it. Report the record written.
