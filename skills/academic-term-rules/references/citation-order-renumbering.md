### 7c. Citation-order diagnosis — heading-guided, "missing ref" ≠ "wrong order" [`manuscript_ref_order.py`]

Diagnose a "cited out of order" flag against the heading outline with `python skills/manuscript-pipeline/scripts/manuscript_ref_order.py <docx>` before moving any caption; most flags are missing refs or draft artifacts. "Never cited" is a per-document verdict (SI items are usually cited from Main) — grep the other document and classify hits as body prose vs caption first. Details: references/citation-order-diagnosis.md

🔴 **`figure_caption_check`'s C2 order flag on an SI CANNOT be cleared by renumbering.** C2 reads the citation order inside the SI's own
body, while the convention numbers SI items by **first citation in the Main**. The two axes disagree
by construction, so C2 keeps flagging a correctly numbered SI. The verdict to use is "does a Main
reader meet S1, S2, S3 in that order"; trust a tool's verdict only when its axis is the convention's.

**Verify a renumber by three checks, not by the tool's exit code:** (1) the multiset of block texts
equals the old texts with the number map applied; (2) re-running the map on the new pairs changes
nothing (it is idempotent); (3) exactly one package member changed. And after renumbering, 🔴 **the
figure generators go stale**: the figure registry and the render scripts' own caption strings can still carry pre-renumber labels, so the entry the registry calls Fig. S13 may be Fig. S1 in the current SI. Re-check index, script captions and sidecars against the current numbers, and map by
caption rather than by index entry.
