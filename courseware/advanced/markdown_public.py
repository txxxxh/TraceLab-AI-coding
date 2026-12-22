import markdown
from markdown.extensions.toc import TocExtension

class Rendering(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(markdown.markdown("**ok**"), "<p><strong>ok</strong></p>")

    def test_titles(self):
        md = markdown.Markdown(extensions=[TocExtension()])
        md.convert("# A\n\n### B\n\n# A")
        self.assertEqual([t["id"] for t in md.toc_tokens], ["a","a_1"])
        self.assertEqual(md.toc_tokens[0]["children"][0]["id"], "b")
