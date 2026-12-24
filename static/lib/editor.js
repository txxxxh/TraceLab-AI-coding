// Display only: the textarea remains the sole source for saves, diffs and IME.
(function () {
  const languages = {
    py: 'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield match case',
    js: 'async await break case catch class const continue default delete do else export extends false finally for from function if import in instanceof let new null of return static super switch this throw true try typeof undefined var void while yield',
    cpp: 'alignas auto bool break case catch char class const constexpr continue default delete do double else enum explicit extern false float for friend if inline int long namespace new noexcept nullptr operator override private protected public register return short signed sizeof static struct switch template this throw true try typedef typename union unsigned using virtual void volatile while size_t NULL',
    json: 'false null true'
  };
  const keywords = Object.fromEntries(Object.entries(languages).map(([k,v]) => [k,new Set(v.split(' '))]));
  const aliases = {py:'py',pyi:'py',js:'js',jsx:'js',mjs:'js',cjs:'js',ts:'js',c:'cpp',h:'cpp',cc:'cpp',cpp:'cpp',cxx:'cpp',hpp:'cpp',hh:'cpp',json:'json'};
  const control = new Set('if elif else for while return break continue try except finally throw catch import from export yield switch case raise'.split(' '));

  function highlight(source, path) {
    const ext = String(path).split('.').pop().toLowerCase();
    if (!Object.hasOwn(aliases, ext) || source.length > 100000) return null;
    const lang = aliases[ext];
    // Consume comments and strings in one pass, including unfinished input.
    const comment = lang === 'py' ? /#[^\n]*|"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)/ :
      /\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)|\x60(?:\\[\s\S]|[^\\\x60])*\x60?/;
    const atom = /"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|\b(?:0[xX][\da-fA-F]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|[a-zA-Z_$][\w$]*/;
    const tokens = new RegExp(comment.source + '|' + atom.source, 'g');
    const parts = [];
    let last = 0;
    for (const match of source.matchAll(tokens)) {
      const value = match[0], start = match.index;
      const end = start + value.length;
      let kind;
      if (/^[#/]/.test(value)) kind = 'comment';
      else if (/^["'\x60]/.test(value)) kind = 'string';
      else if (/^\d/.test(value)) kind = 'number';
      else if (keywords[lang].has(value)) kind = control.has(value) ? 'control' : 'keyword';
      else if (/^\s*\(/.test(source.slice(end))) kind = 'function';
      else if (/^[A-Z]/.test(value)) kind = 'type';
      else kind = 'name';
      if (start > last) parts.push(['', source.slice(last,start)]);
      parts.push([kind,value]);
      last = end;
    }
    if (last < source.length) parts.push(['',source.slice(last)]);
    return parts;
  }

  function init(doc) {
    const shell = doc.getElementById('ideShell');
    const button = doc.getElementById('ideTheme');
    const editor = doc.getElementById('codeEditor');
    const layer = doc.getElementById('codeColors');
    const key = 'tracelab.ide.theme';
    function theme(light) {
      shell.dataset.theme = light ? 'light' : 'dark';
      button.textContent = light ? '☾' : '☀';
      button.setAttribute('aria-pressed', String(light));
    }
    let saved;
    try { saved = localStorage.getItem(key); } catch {}
    theme(saved === 'light');
    button.onclick = () => {
      theme(shell.dataset.theme !== 'light');
      try { localStorage.setItem(key, shell.dataset.theme); } catch {}
    };
    // Keep automatic UI translations away from the source text.
    const root = layer.attachShadow({mode:'open'});
    const content = doc.createElement('div');
    root.append(content);
    const gutter = doc.getElementById('lineGutter');
    function sync() {
      gutter.scrollTop = editor.scrollTop;
      content.style.transform = 'translate(' + (-editor.scrollLeft) + 'px,' + (-editor.scrollTop) + 'px)';
    }
    editor.addEventListener('scroll', sync);
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(sync).observe(editor);
    return path => {
      const parts = highlight(editor.value, path);
      const fragment = doc.createDocumentFragment();
      for (const [kind,text] of parts || []) {
        if (!kind) fragment.append(text);
        else {
          const span = doc.createElement('span');
          span.style.color = 'var(--syntax-' + kind + ')';
          span.textContent = text;
          fragment.append(span);
        }
      }
      content.replaceChildren(fragment);
      editor.classList.toggle('colored', !!parts);
      sync();
    };
  }
  if (typeof module !== 'undefined') module.exports = {highlight, init};
  else window.paintEditor = init(document);
})();
