import { useMemo, type ReactNode } from 'react';

type Language = 'python' | 'json' | 'text';

const PY_KEYWORDS = new Set([
  'False', 'None', 'True', 'and', 'as', 'assert', 'async', 'await', 'break', 'class', 'continue',
  'def', 'del', 'elif', 'else', 'except', 'finally', 'for', 'from', 'global', 'if', 'import', 'in',
  'is', 'lambda', 'nonlocal', 'not', 'or', 'pass', 'raise', 'return', 'try', 'while', 'with', 'yield',
]);

interface Token {
  text: string;
  cls?: string;
}

function tokenizePython(source: string): Token[][] {
  const lines = source.split('\n');
  const out: Token[][] = [];
  let triple: string | null = null;
  for (const line of lines) {
    const tokens: Token[] = [];
    let i = 0;
    let plain = '';
    const flush = () => {
      if (plain) tokens.push({ text: plain });
      plain = '';
    };
    while (i < line.length) {
      if (triple) {
        const end = line.indexOf(triple, i);
        if (end < 0) {
          tokens.push({ text: line.slice(i), cls: 'tok-str' });
          i = line.length;
        } else {
          tokens.push({ text: line.slice(i, end + 3), cls: 'tok-str' });
          i = end + 3;
          triple = null;
        }
        continue;
      }
      const ch = line[i];
      if (ch === '#') {
        flush();
        tokens.push({ text: line.slice(i), cls: 'tok-com' });
        break;
      }
      const rest = line.slice(i);
      const tripleMatch = /^[rbfuRBFU]{0,2}("""|''')/.exec(rest);
      if (tripleMatch) {
        flush();
        const quote = tripleMatch[1];
        const start = tripleMatch[0].length;
        const end = line.indexOf(quote, i + start);
        if (end < 0) {
          tokens.push({ text: rest, cls: 'tok-str' });
          triple = quote;
          i = line.length;
        } else {
          tokens.push({ text: line.slice(i, end + 3), cls: 'tok-str' });
          i = end + 3;
        }
        continue;
      }
      const strMatch = /^[rbfuRBFU]{0,2}("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')/.exec(rest);
      if (strMatch) {
        flush();
        tokens.push({ text: strMatch[0], cls: 'tok-str' });
        i += strMatch[0].length;
        continue;
      }
      const word = /^[A-Za-z_][A-Za-z0-9_]*/.exec(rest);
      if (word) {
        const prev = tokens.length ? tokens[tokens.length - 1] : null;
        if (PY_KEYWORDS.has(word[0])) {
          flush();
          tokens.push({ text: word[0], cls: 'tok-kw' });
        } else if (!plain.trim() && prev && (prev.text === 'def' || prev.text === 'class')) {
          flush();
          tokens.push({ text: word[0], cls: 'tok-def' });
        } else {
          plain += word[0];
        }
        i += word[0].length;
        continue;
      }
      const num = /^\d[\d_.]*/.exec(rest);
      if (num && !/[A-Za-z0-9_]$/.test(plain)) {
        flush();
        tokens.push({ text: num[0], cls: 'tok-num' });
        i += num[0].length;
        continue;
      }
      plain += ch;
      i += 1;
    }
    flush();
    out.push(tokens);
  }
  return out;
}

function tokenizeJson(source: string): Token[][] {
  return source.split('\n').map((line) => {
    const tokens: Token[] = [];
    const re = /("(?:[^"\\]|\\.)*")(\s*:)?|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|\b(true|false|null)\b/g;
    let last = 0;
    let match: RegExpExecArray | null;
    while ((match = re.exec(line))) {
      if (match.index > last) tokens.push({ text: line.slice(last, match.index) });
      if (match[1]) {
        tokens.push({ text: match[1], cls: match[2] ? 'tok-key' : 'tok-str' });
        if (match[2]) tokens.push({ text: match[2] });
      } else if (match[3]) {
        tokens.push({ text: match[3], cls: 'tok-num' });
      } else if (match[4]) {
        tokens.push({ text: match[4], cls: 'tok-kw' });
      }
      last = re.lastIndex;
    }
    if (last < line.length) tokens.push({ text: line.slice(last) });
    return tokens;
  });
}

interface CodeViewProps {
  code: string;
  language: Language;
  label: string;
  maxHeight?: string;
  header?: ReactNode;
}

/** Read-only code listing with line numbers and light syntax tokens. */
export function CodeView({ code, language, label, maxHeight = 'calc(100vh - 220px)', header }: CodeViewProps) {
  const lines = useMemo<Token[][]>(() => {
    if (language === 'python') return tokenizePython(code);
    if (language === 'json') return tokenizeJson(code);
    return code.split('\n').map((text) => [{ text }]);
  }, [code, language]);
  const gutter = String(lines.length).length;

  return (
    <div className="border border-line bg-[#fbfcfd]">
      {header}
      <pre
        aria-label={label}
        tabIndex={0}
        className="scroll-thin overflow-auto py-2 text-[12px] leading-[18px] text-ink"
        style={{ maxHeight }}
      >
        <code>
          {lines.map((tokens, idx) => (
            <div key={idx} className="flex">
              <span
                aria-hidden="true"
                className="sticky left-0 shrink-0 bg-[#fbfcfd] pr-3 pl-3 text-right text-faint select-none"
                style={{ minWidth: `${gutter + 3}ch` }}
              >
                {idx + 1}
              </span>
              <span className="pr-4 whitespace-pre">
                {tokens.length === 0
                  ? ' '
                  : tokens.map((t, j) =>
                      t.cls ? (
                        <span key={j} className={t.cls}>
                          {t.text}
                        </span>
                      ) : (
                        <span key={j}>{t.text}</span>
                      ),
                    )}
              </span>
            </div>
          ))}
        </code>
      </pre>
    </div>
  );
}
