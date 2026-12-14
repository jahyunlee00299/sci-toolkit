## 18b. WORKORDER Write-Time Enforcement

When drafting `new:` values in any WORKORDER-style manuscript insertion/replacement item, apply
academic-term-rules **at write time** — do not defer to a later QC phase.

**Mandatory self-check before finalizing each `new:` field:**

| Check | Pattern to grep | Fix |
|---|---|---|
| Em-dash list | `—` in body text | Replace with a complete sentence or a semicolon-free rephrasing |
| Semicolon splice | `;` joining two independent clauses | Split into two sentences |
| Colon splice | `:` joining an independent clause to another clause | Split or restructure |
| Origin prefix italic | `EcMdh`, `BsLdh`, `ScAdh1` written without italic markup | Apply italic to the species-prefix only: *Ec*Mdh, *Bs*Ldh |
| Cofactor superscript | `NAD+`, `NADP+` without superscript | NAD⁺, NADP⁺ |
| Result figure cited from Methods (§10b) | `Fig. 4a`, `Fig. S7` inside a Methods sentence | Drop the call-out, or move the pointer to Results; keep parameter tables, equation numbers, schemes |

**Why at write-time (not QC-time):** QC scripts catch formatting problems in rendered XML, but
WORKORDER `new:` text is plain text that bypasses XML inspection until after it is applied. Errors
introduced in `new:` fields propagate directly into the document and may survive QC if the QC pass
is not re-run afterward.

**Applies to:** all manuscript WORKORDER `new:` fields — captions, body text, headings, table cells,
footnotes.

**Semicolon-splice detection is a review aid, not a gate on old text.** Most semicolons in a manuscript are list separators (keyword lines, strain genotypes such as `ColE1 ori; T7 promoter; Amp^r`, citation clusters, cross-reference lists); in a typical main-text-plus-SI pair only about one in ten were clause-joining splices, and over half of those sat in captions, table footnotes and SI notes, where a clause-joining `;` is conventional. A rule that fires on the first kind is worse than none. Flag a splice only when the right-hand side opens with a subject and carries a finite verb within a few words, ignore `;` inside `{}`/`()` and keyword lines, and expect a first run on an existing manuscript to return a backlog rather than a regression: triage by context, and let the rule earn its keep on NEW prose.
