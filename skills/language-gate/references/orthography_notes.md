<!-- lang-gate: off -->
# Orthography notes behind the rule tables

Data file for `ko_rules.tsv` and `en_british_american.tsv`. This page quotes wrong forms on
purpose, so it carries a `lang-gate: off` pragma.

## Sources

| source | status | used for |
|---|---|---|
| NIKL 한글 맞춤법, article 11 note 1 (after a vowel or a ㄴ final, 렬/률 is written 열/율) | read on the NIKL norms site | KO-RYUL (jongseong rule in `korean.py`) |
| NIKL notes on 며칠 (origin unclear, so it is written as pronounced) | via NIKL news pages | KO-MYEOCHIL |
| 한글 맞춤법 article 35 note 2 (되어 -> 돼, 되었 -> 됐); article 42 (dependent nouns are spaced) | NIKL pages and secondary summaries | KO-DWAE-*, KO-SP-SU/GEOT/TTAE |
| 한글 맞춤법 articles 30 (사이시옷 in Sino-Korean words: only six exceptions), 39 (-지 않-), 43 (counting units), 47 (auxiliary verbs), 51 (-이/-히), 53 (-ㄹ게) | cited from the 2017 text, not re-opened | KO-GAESU/DAEGA/CHOJEOM, KO-ANH-*, KO-MYEOT/NUM-UNIT, KO-JIANH/SP-YA, KO-ILIL..., KO-KKE |
| 외래어 표기법 and 표준국어대사전 headwords (메시지, 콘텐츠, 타깃, 워크숍, 리더십 ...) | not re-opened | KO-LW-* rows. These spellings are the dictionary headwords; verify a new row on the NIKL standard dictionary before adding it. |
| American spelling policy (the usual -ize / -or / -er / -yze set) | house policy | en_british_american.tsv seed list |
| codespell `dictionary.txt` and `dictionary_en-GB_to_en-US.txt` | installed package data | typo layer at run time; not vendored |

Rule of the table: a row is `certain=Y` only when the wrong form is **not** a standard word and
has exactly one correction. Rows whose wrong form is also a real word stay review-only:
금새 (물건값), 바램 (빛이 바램), 바래요/바랬- (바래다), 구지, 스탭 (step?), ~로 after a consonant
(경로, 통로 ...), ~을/~은 after a vowel (지을, 나은, names).

## What the rules cannot see (by design)

- Context pairs: 로서/로써, 결재/결제, 낫다/낳다, 회수/횟수 (회수 = recovery is a valid word),
  반드시/반듯이, 맞히다/맞추다.
- 되/돼 inside a well-formed eojeol where both readings exist (되고 vs 돼고 is caught, 되 vs 돼
  before a noun is not).
- Particles after Latin letters or digits (HPLC을/를 depends on how the acronym is read).
- Vowel-final noun + 이 (효소이 -> 효소가) and consonant-final + 가: too many verb forms collide.
- Spacing beyond the dependent nouns 수/것/때, '-어야 하다', '-지 않다', units after numerals
  and 몇. kiwipiepy's `space()` covers more but flagged most clean lines in a measured trial.

## English notes

- Explicit word forms only (catalyst, analyses, optimistic, organism never match).
- Capitalized mid-sentence hits (Centre for ..., a Centre in a proper name) are INFO with no fix:
  proper nouns keep their spelling. Quotes and citation lines (et al., (2020), doi, vol., pp.)
  are protected: reported as INFO, never rewritten.
- Unit symbols stay (L, mL); only the spelled-out word changes (litre -> liter).
- `naïve` and `whilst` are listed as British/accented variants; `towards`, `amongst`, `dialogue`,
  `disc` and `tonne` are deliberately absent (accepted in American scientific prose).
