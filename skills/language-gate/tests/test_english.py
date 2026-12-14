# lang-gate: skip-file  (test data carries seeded errors on purpose)
"""English layers: British->American, known misspellings, masking of non-prose."""
import pytest

from langgate import INFO, WARNING, Options, check_text
from langgate.english import british_table

E = Options(checks=("en",), en_dictionary=False)


def en(text, kind="md", opts=E):
    return [f for f in check_text(text, kind, "", opts) if f.category.startswith("en-")]


@pytest.mark.parametrize("brit,am", [
    ("colour", "color"), ("optimise", "optimize"), ("optimisation", "optimization"),
    ("analyse", "analyze"), ("analysed", "analyzed"), ("catalysed", "catalyzed"),
    ("labelled", "labeled"), ("modelling", "modeling"), ("behaviour", "behavior"),
    ("centre", "center"), ("fibre", "fiber"), ("litre", "liter"), ("titre", "titer"),
    ("sulphate", "sulfate"), ("grey", "gray"), ("artefact", "artifact"),
    ("characterisation", "characterization"), ("haemoglobin", "hemoglobin"),
    ("programme", "program"), ("whilst", "while"), ("judgement", "judgment"),
])
def test_british_forms_flagged_with_certain_fix(brit, am):
    fs = en(f"We report the {brit} here.")
    assert len(fs) == 1 and fs[0].category == "en-british"
    assert fs[0].fix == am and fs[0].certain and fs[0].severity == WARNING


@pytest.mark.parametrize("word", ["catalyst", "analyses", "catalyses", "optimistic", "organism",
                                  "characteristic", "analyst", "lysed", "center", "color",
                                  "license", "practice", "program"])
def test_american_and_lookalike_words_pass(word):
    assert en(f"The {word} was fine.") == []


def test_table_never_maps_a_word_to_itself_or_to_another_british_form():
    t = british_table()
    assert all(k != v.lower() for k, v in t.items())
    assert not [v for v in t.values() if v.lower() in t]


def test_capitalized_mid_sentence_is_info_no_certain_fix():
    fs = en("The talk was held at the Francis Crick Centre in London.")
    assert [(f.token, f.severity, f.certain) for f in fs] == [("Centre", INFO, False)]


def test_sentence_initial_capital_keeps_case_in_fix():
    fs = en("Colour codes follow the theme.")
    assert fs[0].fix == "Color" and fs[0].certain


def test_quotes_and_citation_lines_are_protected():
    fs = en('The paper title was "Colour and behaviour of enzymes".')
    assert fs and all(f.severity == INFO and not f.certain for f in fs)
    fs = en("Smith J, et al. Optimisation of titre. J Biotech 2020;12:1-9.")
    assert fs and all(f.protected and not f.certain for f in fs)


def test_misspellings_from_curated_list_and_codespell():
    fs = en("The supertanant was discarded.")
    assert [(f.token, f.fix, f.certain) for f in fs] == [("supertanant", "supernatant", True)]
    pytest.importorskip("codespell_lib")
    fs = en("We recieve the seperate fractions.")
    assert sorted(f.fix for f in fs) == ["receive", "separate"]


@pytest.mark.parametrize("text", [
    "Run `optimise_colour()` before `labelled_data`.",
    "See https://example.org/colour-optimisation for details.",
    "Saved to C:\\Users\\me\\colour_maps\\grey.png and ./figs/colour/grey.svg",
    "Use #1F3864 and the --colour-scheme flag in deck_builder.THEMES.",
    "```\ncolour = grey  # optimise\n```",
])
def test_code_urls_paths_identifiers_are_masked(text):
    assert en(text) == []


def test_python_files_check_comments_and_strings_only():
    src = 'colour = 1  # the colour map\nmsg = "grey box"\nr"colour regex"\n'
    fs = en(src, kind="py")
    assert sorted((f.line, f.token) for f in fs) == [(1, "colour"), (2, "grey")]


def test_html_checks_visible_text_only():
    src = ('<html><head><style>.colour{}</style><script>var colour=1</script></head>'
           '<body><p class="colour">The grey panel</p></body></html>')
    fs = en(src, kind="html")
    assert [f.token for f in fs] == ["grey"]


def test_dictionary_layer_is_info_only():
    pytest.importorskip("spellchecker")
    fs = check_text("The inhibtion constant was measured.", "md", "",
                    Options(checks=("en",), en_dictionary=True))
    assert [(f.category, f.severity) for f in fs] == [("en-unknown", INFO)]


def test_domain_words_never_flagged():
    pytest.importorskip("spellchecker")
    fs = check_text("The isomerase supernatant and lysate with NADPH cofactor.", "md",
                    "", Options(checks=("en",), en_dictionary=True))
    assert fs == []
