import fs from 'fs';
import path from 'path';

// A rule left without its closing brace makes browsers ignore every rule after it, and no
// build step reports it. Check the fork-owned stylesheets are balanced.
const REPO = path.resolve(__dirname, '../../../../..');
const STYLESHEETS = [
  'app/static/app/css/fork.css',
  'coreplugins/guidedgcp/public/workspace.css'
];

// The first line where the nesting goes wrong, or null when the braces balance.
const unbalancedAt = css => {
  const text = css.replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, ' '))
                  .replace(/"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/g, m => m.replace(/[{}]/g, ' '));
  let depth = 0, line = 1, openedAt = [];
  for (const ch of text){
    if (ch === '\n') line++;
    else if (ch === '{'){ depth++; openedAt.push(line); }
    else if (ch === '}'){
      if (--depth < 0) return line;
      openedAt.pop();
    }
  }
  return depth === 0 ? null : openedAt[0];
};

describe('fork stylesheets', () => {
  it('finds an unclosed rule', () => {
    expect(unbalancedAt('a { color: red; }\n.b { color: blue;\n.c { x: y; }')).toBe(2);
    expect(unbalancedAt('a { content: "}"; } /* { */')).toBeNull();
  });

  STYLESHEETS.forEach(file => {
    it(`${file} has no unclosed or extra braces`, () => {
      expect(unbalancedAt(fs.readFileSync(path.join(REPO, file), 'utf8'))).toBeNull();
    });
  });
});

// WS3.1 token checks. `--wo-*` custom properties have two sources: the fixed tokens in
// fork.css and the Theme-derived block in the wo_theme_tokens.css template.
const TOKEN_TEMPLATE = 'app/templates/app/wo_theme_tokens.css';
const TOKEN_USERS = [
  'app/static/app/css/fork.css',
  TOKEN_TEMPLATE,
  'app/static/app/js/css/TaskListItem.scss',
  'coreplugins/guidedgcp/public/workspace.css'
];

const read = file => fs.readFileSync(path.join(REPO, file), 'utf8');
const stripComments = css => css.replace(/\/\*[\s\S]*?\*\//g, '');
// Names declared as `--wo-x:` (a var() read has no colon after the name).
const definitions = css => (stripComments(css).match(/--wo-[a-z0-9-]+(?=\s*:)/g) || []);
// Every `var(--wo-x ...)` read: [name, hasFallback].
const reads = css => {
  const out = [];
  const re = /var\(\s*(--wo-[a-z0-9-]+)\s*(,)?/g;
  let m;
  const text = stripComments(css);
  while ((m = re.exec(text)) !== null) out.push([m[1], !!m[2]]);
  return out;
};

describe('--wo-* tokens', () => {
  const forkDefs = definitions(read('app/static/app/css/fork.css'));
  const themeDefs = definitions(read(TOKEN_TEMPLATE));

  it('finds definitions and reads', () => {
    expect(definitions('a{--wo-x: 1; color: var(--wo-y, red);} /* --wo-z: 2 */')).toEqual(['--wo-x']);
    expect(reads('a{color: var(--wo-y, red); b: var( --wo-z )}')).toEqual([['--wo-y', true], ['--wo-z', false]]);
  });

  it('defines the ten Theme-derived tokens in the template', () => {
    expect(themeDefs.length).toBe(10);
  });

  it('defines no token in two sources, or twice in one', () => {
    const all = forkDefs.concat(themeDefs);
    const dupes = all.filter((name, i) => all.indexOf(name) !== i);
    expect(dupes).toEqual([]);
  });

  it('defines every token that is read', () => {
    const defined = new Set(forkDefs.concat(themeDefs));
    const missing = [];
    TOKEN_USERS.forEach(file => {
      reads(read(file)).forEach(([name]) => {
        if (!defined.has(name)) missing.push(`${file}: ${name}`);
      });
    });
    expect(missing).toEqual([]);
  });

  it('gives every Theme-derived read a literal fallback', () => {
    const themeDerived = new Set(themeDefs);
    const bare = [];
    TOKEN_USERS.forEach(file => {
      reads(read(file)).forEach(([name, hasFallback]) => {
        if (themeDerived.has(name) && !hasFallback) bare.push(`${file}: ${name}`);
      });
    });
    expect(bare).toEqual([]);
  });

  it('uses no rem in fork.css or the token template', () => {
    // Bootstrap 3 sets html{font-size:10px}, so rem renders at a tenth of its size.
    ['app/static/app/css/fork.css', TOKEN_TEMPLATE].forEach(file => {
      expect(stripComments(read(file)).match(/[0-9.]rem\b/g)).toBeNull();
    });
  });
});

describe('Roboto', () => {
  const css = read('app/static/app/fonts/Roboto.css');
  const urls = (css.match(/url\(([^)?]+)(\?[^)]*)?\)/g) || []).map(u => u.replace(/url\(|\?[^)]*\)|\)/g, ''));

  it('declares 400 and 700 in latin and latin-ext with font-display: swap', () => {
    expect(urls.sort()).toEqual([
      'Roboto-normal-400-latin-ext.woff2', 'Roboto-normal-400-latin.woff2',
      'Roboto-normal-700-latin-ext.woff2', 'Roboto-normal-700-latin.woff2'
    ]);
    expect((css.match(/font-display: swap/g) || []).length).toBe(4);
  });

  it('has every font file and the licence text next to it', () => {
    urls.concat(['Roboto-OFL.txt', 'Inter-OFL.txt']).forEach(f => {
      expect(fs.existsSync(path.join(REPO, 'app/static/app/fonts', f))).toBe(true);
    });
  });

  it('applies --wo-font to the body, with Inter still in the stack', () => {
    const fork = read('app/static/app/css/fork.css');
    expect(fork).toMatch(/body\s*\{\s*font-family:\s*var\(--wo-font\)/);
    expect(fork).toMatch(/--wo-font:\s*"Roboto",\s*"Inter"/);
  });
});
