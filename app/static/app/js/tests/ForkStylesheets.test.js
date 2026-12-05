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
