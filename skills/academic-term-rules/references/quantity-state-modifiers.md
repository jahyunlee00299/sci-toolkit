## 19. Quantity and State Modifiers (vague/imprecise quantity-and-state language) [Manual review required]

Only one sub-topic below (hedging-as-evasion) has confirmed evidence behind it so
far. The other named sub-topics (vague back-references, optimality/extremum language, empty
intensifiers, resource-cost euphemisms, unit-of-work nouns, magnitude/change precision) are
unwritten placeholders — treat them as "watch for this if it comes up," not as an enforced rule,
until real examples are collected and added here.

**Hedging-as-evasion** [Manual review required]: a sentence that states a real result in terms of
falling short of an internally-chosen standard, when the actual value is favorable, undermines the
paper's own finding. Test: if the surrounding numbers show the result is good, does the sentence's
framing make it sound worse than it is? If yes, restate the finding directly (state the value, state
the standard only if the standard itself is load-bearing for the argument) rather than leading with
the shortfall.

| Pattern (avoid) | Fix |
|---|---|
| "X falls short of the Y threshold in some cases" (when X exceeds Y in the reported cases) | State the achieved range directly; only mention the threshold if a real case fails it |
| "a cautious lower bound was taken" (unsupported self-defense) | State what was actually assumed and why, with the number |
| "it should be noted that..." followed by a caveat that contradicts the main claim without new information | Either integrate the caveat's actual content into the main sentence, or delete if it adds nothing the reader needs |

Worked example (generic), before and after:
- Before: "Recovery was 91-93%, which falls short of the 85% limit in some runs, though it stayed near the limit."
- After: "Recovery was 91-93%, above the 85% limit in every run."

Every reported value already exceeds the limit, so "falls short" reads as a shortfall that the data
do not show. State the achieved range, compare it with the limit in the direction the numbers
actually go, and mention a shortfall only for a sample that really fails. Defensive labels such as
"a cautious lower bound was taken" get the same treatment: replace them with the actual
assumption and its numeric basis.
