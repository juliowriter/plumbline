"""How the report page shows text that the model wrote about someone else's repository."""

from plumbline.web.app import code_names


def test_names_in_backticks_become_code():
    assert code_names("Run `npm test` first") == "Run <code>npm test</code> first"


def test_text_cannot_add_html():
    shown = code_names("`<script>x</script>` <b>&")
    assert shown == "<code>&lt;script&gt;x&lt;/script&gt;</code> &lt;b&gt;&amp;"


def test_a_single_backtick_stays():
    assert code_names("a ` b") == "a ` b"
