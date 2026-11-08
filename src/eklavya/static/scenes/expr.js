// Tiny safe expression compiler: numbers, names, + - * / ^, calls to a fixed function set.
// No eval / Function: spec strings are parsed into closures, unknown names throw at compile time.
const FUNCS = {
  sin: Math.sin, cos: Math.cos, tan: Math.tan, exp: Math.exp, log: Math.log, ln: Math.log,
  sqrt: Math.sqrt, abs: Math.abs, tanh: Math.tanh, floor: Math.floor, ceil: Math.ceil, sign: Math.sign,
  atan: Math.atan, asin: Math.asin, acos: Math.acos, min: Math.min, max: Math.max, pow: Math.pow,
  sigmoid: (v) => 1 / (1 + Math.exp(-v)), relu: (v) => Math.max(0, v),
};
const CONSTS = { pi: Math.PI, e: Math.E };
const cache = new Map();

export function compile(src, names) {
  const key = src + '|' + names.join(',');
  if (cache.has(key)) return cache.get(key);
  const toks = src.match(/\d+\.?\d*|\.\d+|[A-Za-z_]\w*|[-+*/^(),]|\S/g) || [];
  let i = 0;
  const peek = () => toks[i];
  const take = (want) => {
    if (want && toks[i] !== want) throw new Error(`expected '${want}' in "${src}"`);
    return toks[i++];
  };
  function atom() {
    const tok = take();
    if (tok === undefined) throw new Error(`unexpected end of "${src}"`);
    if (/^[\d.]/.test(tok)) { const n = parseFloat(tok); return () => n; }
    if (tok === '(') { const inner = sum(); take(')'); return inner; }
    if (/^[A-Za-z_]/.test(tok)) {
      if (peek() === '(') {
        take('(');
        const fn = FUNCS[tok];
        if (!fn) throw new Error(`unknown function '${tok}'`);
        const args = [];
        if (peek() !== ')') { do { args.push(sum()); } while (peek() === ',' && take(',')); }
        take(')');
        return (v) => fn(...args.map((a) => a(v)));
      }
      if (names.includes(tok)) return (v) => v[tok];
      if (tok in CONSTS) return () => CONSTS[tok];
      throw new Error(`unknown name '${tok}'`);
    }
    throw new Error(`unexpected '${tok}' in "${src}"`);
  }
  function power() {
    const base = atom();
    if (peek() === '^') { take('^'); const exp = unary(); return (v) => Math.pow(base(v), exp(v)); }
    return base;
  }
  function unary() {
    if (peek() === '-') { take(); const x = unary(); return (v) => -x(v); }
    if (peek() === '+') { take(); return unary(); }
    return power();
  }
  function product() {
    let left = unary();
    while (peek() === '*' || peek() === '/') {
      const op = take(), right = unary(), l = left;
      left = op === '*' ? (v) => l(v) * right(v) : (v) => l(v) / right(v);
    }
    return left;
  }
  function sum() {
    let left = product();
    while (peek() === '+' || peek() === '-') {
      const op = take(), right = product(), l = left;
      left = op === '+' ? (v) => l(v) + right(v) : (v) => l(v) - right(v);
    }
    return left;
  }
  const fn = sum();
  if (i < toks.length) throw new Error(`unexpected '${toks[i]}' in "${src}"`);
  cache.set(key, fn);
  return fn;
}

// number or expression string -> number, given a scope object of values
export function evalNum(value, scope) {
  if (typeof value === 'number') return value;
  if (typeof value !== 'string') return NaN;
  return compile(value, Object.keys(scope))(scope);
}

// names (identifiers) a spec fragment mentions, to know which params an object depends on
export function mentionedNames(fragment, candidates) {
  const text = JSON.stringify(fragment);
  return candidates.filter((n) => new RegExp(`(?<![A-Za-z0-9_])${n}(?![A-Za-z0-9_])`).test(text));
}
