import test from 'node:test';
import assert from 'node:assert/strict';
import editor from '../../static/lib/editor.js';

for (const [path,code,comment] of [
  ['a.py','def add(x):\n\treturn x // 2 # 中文', '# 中文'],
  ['a.js','const url = "https://test"; // link','// link'],
  ['a.c','int main(void) { /* first\nsecond */ return 0; }','/* first\nsecond */'],
  ['a.cpp','auto msg = "<script>"; // note','// note']
]) {
  test('offline highlighting: '+path,()=>{
    const tokens = editor.highlight(code,path);
    assert.equal(tokens.map(t=>t[1]).join(''),code);
    assert.ok(tokens.some(([k])=>k==='keyword'));
    assert.deepEqual(tokens.filter(t=>t[0]==='comment'),[['comment',comment]]);
  });
}

test('plain fallback and incomplete text',()=>{
  assert.equal(editor.highlight('raw','notes.md'),null);
  assert.equal(editor.highlight('x'.repeat(100001),'a.py'),null);
  assert.deepEqual(editor.highlight('"""abc\n#def','a.py'),[['string','"""abc\n#def']]);
});

test('theme persists, rendering preserves text and scroll offsets',t=>{
  const storage=new Map();
  globalThis.localStorage=storage;
  storage.setItem=storage.set;
  storage.getItem=storage.get;
  t.after(()=>delete globalThis.localStorage);
  const nodes={
    ideShell:{dataset:{}},ideTheme:{setAttribute(){}},lineGutter:{},
    codeEditor:{value:'return 42',scrollLeft:10,scrollTop:21,classList:{toggle(){}},addEventListener(){}},
    codeColors:{attachShadow(){return {append(node){nodes.content=node;}}}}
  };
  const doc={getElementById:id=>nodes[id],createDocumentFragment:()=>({append(){}}),
    createElement:()=>({style:{},replaceChildren(){}})};
  const paint=editor.init(doc);
  assert.equal(nodes.ideShell.dataset.theme,'dark');
  nodes.ideTheme.onclick();
  editor.init(doc)('example.py');
  assert.equal(nodes.ideShell.dataset.theme,'light');
  assert.equal(nodes.content.style.transform,'translate(-10px,-21px)');
  assert.equal(nodes.lineGutter.scrollTop,21);
  paint('example.py');
  assert.equal(nodes.codeEditor.value,'return 42');
});
