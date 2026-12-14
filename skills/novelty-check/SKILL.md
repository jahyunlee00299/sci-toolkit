---
name: novelty-check
description: "Before writing 'not reported before'/first/generalizable claims or starting a project: split the claim into target and method axes, search each separately and cross-domain via OpenAlex/PubMed (+ KCI for Korean journals), adversarially verify the hits. Triggers: first-claim check, prior art check, novelty verification, is this new"
license: MIT license
metadata:
    skill-author: Lab Researcher
---

# Novelty Check

A novelty claim is checked by searching for what would refute it, on the axis where the refutation
would live. The typical miss: a manuscript claims a "general strategy" for stabilizing an enzyme,
the authors search only their target words (the enzyme name, the organism), and never reach a paper
that used the same strategy on an unrelated enzyme family. Target words can never reach a paper
about a different target; the method axis, worded without any target term, can.

## When to use

- A sentence in a manuscript, patent disclosure, grant or slide says first / novel / not reported /
  generalizable / blueprint / platform / unprecedented.
- Starting a project whose value rests on "nobody has done this".
- NOT for a review of a topic (`literature-review`), a quick paper lookup (`research-search`), or
  grading someone else's paper (`scholar-evaluation`).

## Procedure

1. **Freeze the claim** as one sentence in the author's own words. Do not look at candidate prior art
   yet; extract keywords from the claim and the abstract only (never from a paper you already know
   is the answer: that makes the test pass by construction).
2. **Decompose** into axes:
   - **A, target**: molecule / enzyme / product / organism.
   - **B, method**: route / catalyst / cofactor scheme / process concept, worded with every target
     word removed.
   - **C, combination**: A and B together (this is the claim as literally written).
   A generalization marker (generalizable, blueprint, platform, general strategy) makes axis B
   mandatory and cross-domain; a target-only claim ("first X to Y") still needs B because the route
   may exist for a sibling target.
3. **Search each axis separately** with `scripts/novelty_search.py` (read-only OpenAlex, no key):
   ```bash
   python skills/novelty-check/scripts/novelty_search.py \
     --axis A="<target query>" --axis B="<method query, no target words>" \
     --axis B="<method query 2>" --axis C="<combination>" \
     --target-terms "<target words, comma list>" --method-labels B --from-year <this year - 1> -n 8
   ```
   **Korean-journal side (KCI, title search)**: add `--kci A="<term>" --kci B="<method term>"` (term
   may be Korean or English; several words are ANDed, so keep it short). Needs the environment
   variable `KCI_API_KEY` (a data.go.kr service key); without it the output says `BLIND` for Korean
   journals and the verdict scope must say Korean journals were not checked. It searches titles only
   (abstracts come back but are not searched), returns DOI + keywords, and a zero count is not
   absence. Domestic papers matter for Korean-lab claims: a Korean food-science paper is invisible to
   OpenAlex-only sweeps.
   Biomedical questions: add PubMed through `research-search`. The script prints a WARNING when a B
   query still contains a target word, and a table of works hit on 2+ axes.
4. **Cross-domain sweep for axis B (HARD)**: at least 3 queries that name a different product class
   or industry in place of the target: peptide / nucleoside / terpene / fine-chemical /
   pharma-intermediate manufacture, plus a "title-style" query ("biocatalytic cascades enable
   manufacture of ..."). Mechanism wording alone often fails to surface the paper (see the example
   below).
5. **Recency pass**: repeat the B queries with `--from-year` set to last year. OpenAlex relevance
   ranking buries new papers under older review articles.
6. **Adversarial verification of the top hits** (open the paper, not the title): for each of the 3-5
   closest hits record what it actually did on axis A and on axis B, and whether it is the *same*
   mechanism or only a shared keyword. Both directions count: a keyword hit that is a different
   mechanism is not prior art, and a non-hit is not absence. Hand a multi-axis or doubtful case to an
   independent verifier whose job is to refute the claim.
   Record the reading depth per hit (full text / abstract only). An abstract that does not mention a
   method (e.g. an optimizer) does not show the paper lacks it; a full-text read can move a hit closer.
   If the publisher blocks the fetch, try a repository or open-access copy found via OpenAlex
   locations; if none, keep the hit marked "abstract only", treat it as unresolved on axis B, and say
   so in the verdict scope. Correct any earlier statement the full text contradicts.
7. **Verdict, in the claim record** (the file the claim lives in): one of
   - `Confirmed-novel (scope: <axes, queries, DBs, date>)`: only if the B cross-domain sweep ran and
     returned nothing equivalent;
   - `Narrowed: <rewritten claim>` with the closest prior art named;
   - `Pre-empted by <DOI>`;
   - `INCOMPLETE`: B sweep not run or a backend failed (script exit 2 = BLIND). Never a clean pass.
   Absence is always relative to the stated search scope; write the scope next to the verdict.
8. **Rewrite the sentence** to what the evidence supports (target-first claims survive far more
   often than generalized ones). Avoid self-referential novelty wording ("to our knowledge, we are
   the first") in the final text unless the verdict is Confirmed-novel with a written scope.

## Worked example (invented)

Claim: "the first general strategy for raising enzyme thermostability by an engineered surface
salt-bridge network, shown on malate dehydrogenase".
- Axis A (target words, "malate dehydrogenase thermostable"): returns characterization papers of
  thermophilic homologs. None engineers salt bridges, so a target-only search would call the claim
  novel.
- Axis B (method words with no target term, "engineered surface salt bridge network
  thermostability"): returns the same strategy applied to other enzyme families. The "general
  strategy" part of the claim is refuted; "on malate dehydrogenase" may still stand.
- Cross-domain sweep (step 4): repeat Axis B with a different enzyme class or application field in
  the query, because method papers are titled after their own target and rank low on mechanism
  words alone.
- Rewrite: "a surface salt-bridge network, a strategy established for other enzyme families,
  raises the thermostability of malate dehydrogenase". Target-first, with the prior art cited.

A dry run on a claim whose answer is already known shows only that the tooling can surface the
paper, not that the queries would have been chosen blind. That is why the cross-domain sweep is a
fixed step and not left to inspiration.

## Limits

- KCI covers Korean journals by TITLE only (no abstract search, no authors/year in this service).
- OpenAlex relevance search is not a patent or full-text search: patent prior art needs a separate
  route (state the gap in the verdict). Conference abstracts, theses and non-indexed preprints are
  invisible.
- The script reads titles and metadata; closeness is judged only in step 6.
- Offline self-checks: `scripts/tests/test_novelty_search.py` (pytest) or `novelty_search.py --self-test`.
- A zero-hit B query is recorded with its exact wording; do not conclude absence from one query.

## Related skills

`research-search` (backends: OpenAlex/PubMed) · `literature-review` (full review once novelty is
settled) · `patent-invention-disclosure` (novelty/prior-art claims in an invention disclosure) ·
`manuscript-pipeline` (where the claim sentence lives) · `scholar-evaluation` (grading others'
claims) · `scientific-validation` (numbers, not novelty) · `repo-method-audit` (our method vs analog
studies and their code; its OpenAlex sweep imports this skill's `fetch_json`, so keep that
signature) · `researcher-finder` (who wrote a hit).
