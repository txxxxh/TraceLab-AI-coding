import markdown
from markdown.extensions.toc import TocExtension, unique, nest_toc_tokens
from markdown.extensions.tables import TableExtension
from markdown.extensions.footnotes import FootnoteExtension
from markdown.blockprocessors import BlockProcessor

SAMPLE = {"text":"Hello"}
EXPECTED = {"html":"<p>Hello</p>","toc":[]}

class Publishing(unittest.TestCase):
    def test_backtrack(self):
        calls = []
        class Decline(BlockProcessor):
            def test(self, parent, block):
                return True
            def run(self, parent, blocks):
                calls.append(blocks[0])
                return False
        md = markdown.Markdown()
        md.parser.blockprocessors.register(Decline(md.parser),"decline",200)
        self.assertEqual(md.convert("a\n\nb"),"<p>a</p>\n<p>b</p>")
        self.assertEqual(calls,["a","b",""])

    def test_table(self):
        for flag in [False,True]:
            html = markdown.markdown("a|b\n:---|---:\n" + r"a\|b|"+chr(96)+"c|d"+chr(96)+"\ne|f|g",
                                     extensions=[TableExtension(use_align_attribute=flag)])
            self.assertEqual(html.count("<td "),4)
            self.assertIn("a|b",html)
            self.assertIn("<code>c|d</code>",html)
            self.assertIn('align="right"' if flag else 'style="text-align: right;"',html)

    def test_footnotes(self):
        md = markdown.Markdown(extensions=[FootnoteExtension()])
        html = md.convert("a[^n] b[^n]\n\n[^n]: **note**")
        self.assertEqual(html.count('class="footnote-backref"'),2)
        self.assertIn("<strong>note</strong>",html)
        self.assertEqual(md.reset().convert("plain"),"<p>plain</p>")

    def test_unique(self):
        ids = {"a","a_1","a_2"}
        self.assertEqual(unique("a_1",ids),"a_3")
        self.assertIn("a_3",ids)
        self.assertEqual(unique("",ids),"_1")

    def test_scale(self):
        rows = [dict(level=i%6+1,id=str(i),children=[]) for i in range(6000)]
        tree = nest_toc_tokens(rows)
        self.assertEqual(len(tree),1000)
        self.assertEqual(tree[-1]["children"][0]["id"],"5995")
