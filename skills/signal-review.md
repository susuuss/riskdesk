# Signal review SOP

When asked to review a price or market-data alert:

1. Fetch the alert and note its symbol, type and severity.
2. Pull quotes for the symbol from **all** reference sources.
3. Run the median deviation check. The median is the consensus — never trust a
   single source as truth.
4. Attribute the cause: one source out of band while the others agree tightly
   points to a stale or faulty feed; all sources moving together points to a
   genuine market move.
5. Report with the evidence table, your assessment, and a human-review
   checklist. You never close alerts or change configuration yourself.
