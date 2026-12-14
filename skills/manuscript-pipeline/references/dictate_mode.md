# Dictate mode: the author talks, the skill writes the paper through

Design rationale: `references/dictate_design.md`. This file is the operating procedure: when
the mode applies, the exact commands of each turn, what overrides the editing defaults, what
is never asked, and where the hooks plug in. Every command is `python scripts/dictate_run.py
<command>` (run from `manuscript-pipeline/`); RUN defaults to the open run.

## 1. When it applies

Start phrases (Korean and English, any wording with the same intent): "내가 말할 테니 논문
써줘", "구술로 논문 쓰자", "말로 할게, 논문으로 만들어줘", "내가 얘기하면 논문 써", "I will
talk, write the paper", "let me dictate the paper", "I'll tell you the results, you write it".

Not this mode:

| The author has | Mode |
|---|---|
| an existing manuscript to change (a docx, pasted English) | `section-revise` (or `docx-edit`) |
| files (slides, rawdata, figures, notes) and no talking | a scaffold step: build the skeleton from the files first |
| a spoken plan or memo that is not a paper | restructure it into a plan document; no paper run |
| a dictate run that reached `done` | `section-revise` on its `draft_vNNN.docx` |

## 2. Start

```bash
python scripts/dictate_run.py start [<paper_id>] [--data-root <folder with raw/ and protocol/>] [--session SID]
```

`start` binds the run to the session that runs it (`--session`, default env
`CLAUDE_CODE_SESSION_ID`; it prints `bound to session ...` or `UNBOUND`): only that session's
prompts are captured (section 6). If the router saved the start message because it already
carried content, `start` records it as turn T01. Nothing is asked. No id = `draft-<yymmdd>`. The run folder is `~/manuscript-drafts/<id>/`, a
git repo outside any synced library (decision 1); an existing id is refused, `resume <id>`
reopens it. `--data-root` names the folder whose `raw/` (csv/tsv) and `protocol/`
(`PROT-NNN_vN.md`) the reconcile step reads; without it the run folder itself is read and a
run with neither is BLIND at reconcile. Then tell the author in one line: "talk in any order;
I write as you go".

## 3. Each turn (the loop)

1. **Capture.** The transcript hook runs `turn` with the author's message (section 6). With no
   hook, save the message verbatim to a file and run `turn --text-file <file>`. The text is
   stored byte for byte as `transcript/T##.txt` and split into `units.json`; the model only
   reads it.
2. **Intake.** Classify the new units into `ledger.json` by `references/dictate_intake.md`;
   `intake-check` must exit 0. Questions (optional, at most 4 per turn, 20 per run, each with
   a recommended answer): `ask --text ... --recommend ... --slot ...`; over budget = exit 1,
   the gap stays a hole. An "I do not know" answer: `answer <QID> --unknown`.
3. **Drive.** `drive` takes the run from the ledger to a rendered docx: reconcile, provisional
   plan, citation steps that need no lane, one fresh sonnet lane per section that needs
   drafting, the gate, the docx render step (`DICTATE_RENDERER`). It stops with one line at the first step
   that is not done (exit 1). A spoken-vs-rawdata conflict does not stop it: it is a `num`
   hole in the text and a line of the decision list. Statements about the field are drafted
   as `cite` holes until a stored source closes them (`citations/needs.json` is the request
   for a search step, `research-search`; `citations/candidates.json` is ingested on the next
   drive).
4. **Reply.** `close-turn` prints the fixed reply shape from disk: progress board, what was
   written this turn (section, paragraphs, words), the open questions of this turn with
   their recommended answers, the docx path. Show it as it is; add at most one sentence.
   Never compose the board from memory.

## 4. End of the talk

When the author says the talk is over ("다 말했어", "여기까지", "끝", "that's all"):

1. `decisions` writes the ONE decision list into `DECISIONS.md` (spoken-vs-rawdata conflicts
   from reconcile, plan items: journal, priority wording, interpretations the author did not
   state; open citations) and records the decision turn. Show the list numbered; the author
   answers once. A second decision turn is refused (exit 1).
2. The answers are a turn like any other: capture, intake (a choice of value = a correction
   item, a journal = a decision item), `drive` (the paragraphs that rested on what changed are
   redrafted), `close-turn`.
3. `finish` sets the phase to `done` and clears the open-run pointer. From there on the paper
   is edited in `section-revise`; promotion into the paper's canonical lineage is a later step.

Closed decision categories (design 2.1 step 3): journal, claim scope and strength,
first/novel wording, include or exclude a result, display count, spoken-vs-rawdata conflicts,
interpretations the author did not state, reference-library writes.

## 5. Rule precedence and what is never asked

Dictate overrides these editing defaults of SKILL.md (they would stall a straight run), and
maps each to the end decision list:

| Editing default | In dictate mode |
|---|---|
| open the canonical in Word and edit there (working default 2, docx MUST 3-g) | no Word session: the run renders `draft_vNNN.docx` snapshots |
| one tracked change per option, recommended option applied first (default 3) | no options during the talk; choices the author owns go to the one decision list |
| a structure change (move, merge, add a paragraph) is an author option | the section packet and the provisional plan decide the structure; scope changes are decision-list items |
| the paragraph plan is shown before writing (Step 0c) | the provisional `ARGUMENT_PLAN.yaml` is the plan; it is confirmed at the decision turn |
| every option passes `proposal_lint.py` before it is shown (default 4) | every paragraph passes the two gates (`draft_ground.py`, `dictate_packet.py --check`) before it is kept |

Never asked: vocabulary, connectives, sentence order, tone, paragraph order (gated
mechanically or decided by the recipes); a question already answered "I do not know"; a
fact the transcript already holds. A missing fact is a hole, never a blocking question.

## 6. Optional hooks (the contract a harness integration implements)

The mode works without any hook: the main session records each author message with `turn
--text-file <file>` and ends each turn with `close-turn`. A harness that supports prompt and
stop hooks can automate both. The commands below are the whole contract; the hook scripts
themselves are not shipped.

| Hook | Event | Command | Exit handling |
|---|---|---|---|
| transcript capture | prompt submitted, only in the session the pointer is bound to | `python <skill>/scripts/dictate_run.py turn --text-file - --pointer P` with the prompt text on stdin | 0 recorded or `ALREADY` (same text twice); 1 nothing recorded (no open run, run done, empty text); 2 BLIND (unreadable state or non-UTF-8 text): print a one-line warning, never block the prompt |
| stop check | turn ends, only in the bound session | `python <skill>/scripts/dictate_run.py stop-check --pointer P` | 0 allow; 1 block once with the `PENDING` lines as the reason (a repeated stop passes, so it never loops); 2 warn, do not block |

A start phrase router, if any, only tells the model to run `dictate_run.py start`; a message
that talks about the phrase (quoted, or about hooks or tests) is not a start.

**Binding.** The pointer carries the session id `start` / `resume` / `bind` stamped
(`--session`, default env `CLAUDE_CODE_SESSION_ID`, which equals the hook payload's `session_id`). The
hooks act only when the payload's `session_id` equals it: another session's prompt is never
captured and its Stop is never blocked. An unbound pointer (schema 1, or `start` without a
session id) captures nothing; `bind [--session SID]` binds the open run to the current session
(for example after a resume in a new session). While the bound run captures, the talk is not treated as an editing request in that session.

**Skip rule** (a skipped prompt is not a turn; the hook prints one line saying so): a slash
command (leading `/` or `<command-name>`), a shell line (leading `!`), a machine payload (task
notification, system reminder, local-command output), a subagent prompt. Everything else is
recorded byte for byte, including short replies and answers to questions: it skips too little
rather than lose speech. A duplicate prompt is one turn (`ALREADY`).

**Pause / resume.** A whole message that says only "구술 멈춰" / "구술 중지" / "받아쓰기 멈춰"
/ "dictate pause" pauses capture (normal editing routing comes back); "구술 재개" / "구술 다시" /
"dictate resume" resumes it. Neither phrase is recorded. The flag file sits next to the
pointer (`<pointer>.paused`) and is tied to the run it paused.

**Fail open.** Every hook exits 0 and never blocks a prompt. No pointer file = the capture
hook is not started at all and the routers and Stop hook return on a file test (no Python).
Kill switch: env `DICTATE_HOOKS_ON=0` silences capture and the stop check.

Open-run pointer: `~/.manuscript_dictate/open_run.json` (override: env `DICTATE_POINTER`,
or `--pointer FILE` on any command), written by `start` / `resume` / `bind`, cleared by `finish`:

```json
{"schema": 2, "paper_id": "<id>", "run": "<absolute run path>", "opened": "<ISO time>", "session": "<session id>" | null}
```

No file, or `"run": null`, means no run is open; a hook that finds none does nothing. State
root `~/manuscript-drafts` (override: env `DICTATE_ROOT` or `--root`). `stop-check` blocks
on: intake problems (a unit not taken in, a number lost, a transcript altered), gate record
findings (a stale, failed, unrecorded or missing slice), and a turn with no reply
(`close-turn`). Drafting progress is not a stop reason: `drive` can be waiting on the author,
and that is on the reply board instead.

## 7. Resume after a cut session

`which` (or `resume <id>`, which binds the run to the new session; with the run still open
use `bind`), then `status` (the board), then `drive`. Everything is recomputed
from disk: a lane cut mid-paragraph loses that paragraph only (`dictate_state.py next` names
it), and a turn whose intake did not finish shows as intake problems.
