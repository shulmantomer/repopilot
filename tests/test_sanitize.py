from repopilot_eval.sanitize import make_replacements, path_variants, sanitize_obj, sanitize_text

HOME = r"C:\Users\someone"
TEMP = r"C:\Users\someone\AppData\Local\Temp"
REPO = r"C:\work\repo"


def test_path_variants_cover_windows_spellings():
    assert path_variants(HOME) == ["/c/Users/someone", "C:/Users/someone", HOME]


def test_path_variants_skip_trivial_paths():
    assert path_variants("/") == []
    assert path_variants("/home/someone") == ["/home/someone"]


def test_the_most_specific_path_is_replaced_first_ignoring_case():
    replacements = make_replacements(repo_root=REPO, home=HOME, temp=TEMP)
    text = (
        r"C:\Users\someone\AppData\Local\Temp\x.py | c:/users/SOMEONE/.cache | "
        r"C:\work\repo\src\a.py | /c/Users/someone"
    )

    assert sanitize_text(text, replacements) == r"<tmp>\x.py | ~/.cache | <repo>\src\a.py | ~"


def test_sanitize_obj_walks_keys_values_and_lists():
    replacements = make_replacements(home=HOME)
    data = {HOME + r"\key": [HOME + r"\value", 3, None, {"nested": "C:/Users/someone/x"}]}

    assert sanitize_obj(data, replacements) == {r"~\key": [r"~\value", 3, None, {"nested": "~/x"}]}
