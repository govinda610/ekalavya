"""The languages of online tests: which ones this computer can run, how an answer is compiled and
started, and the code around a function that reads its arguments and hands back what it returns.

Python answers are run by ek_cases.py itself; the others are described here by `plan`.
"""

from __future__ import annotations

import functools
import glob
import json
import os
import re
import shutil
import subprocess
import sys

NAMES = {"python": "Python", "java": "Java", "cpp": "C++", "javascript": "JavaScript"}
ENDINGS = {"python": "py", "java": "java", "cpp": "cpp", "javascript": "js", "sql": "sql"}
# seconds for one case: the quicker the language, the less a slow method may hide behind it
LIMITS = {"python": 4.0, "java": 2.0, "cpp": 1.0, "javascript": 2.0, "sql": 4.0}
INSTALL = {"java": "a JDK, version 17 or later", "cpp": "g++ (on a Mac: xcode-select --install)", "javascript": "Node.js, version 18 or later"}


# --- what is installed ------------------------------------------------------------------------------

def _which(name: str) -> str | None:
    return shutil.which(name) or shutil.which(name, path="/usr/local/bin:/opt/homebrew/bin:/usr/bin")


def _said(*argv: str) -> str:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=20)
        return (r.stdout + r.stderr).strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _java_homes() -> list[str]:
    mac = [_said("/usr/libexec/java_home"), *sorted(glob.glob("/opt/homebrew/opt/openjdk*"))] if sys.platform == "darwin" else []
    # /usr/bin/javac exists on every Mac, also without Java, so there it is not a sign of anything
    here = "" if sys.platform == "darwin" else _which("javac")
    return [os.environ.get("JAVA_HOME", ""), *mac, os.path.dirname(os.path.dirname(os.path.realpath(here))) if here else ""]


@functools.lru_cache(maxsize=None)
def tools(lang: str) -> dict | None:
    """The programs of a language with full paths, and the folders the sandbox must let them read.
    None if they are not installed."""
    if lang == "python":
        return {"dirs": ()}
    if lang == "java":
        for home in filter(None, _java_homes()):
            home = os.path.realpath(home)
            m = re.search(r'version "(\d+)', _said(f"{home}/bin/java", "-version"))
            if m and int(m[1]) >= 17 and os.path.exists(f"{home}/bin/javac"):
                return {"java": f"{home}/bin/java", "javac": f"{home}/bin/javac", "dirs": (home, *glob.glob("/etc/java-*-openjdk"))}
        return None
    if lang == "cpp":
        if sys.platform == "darwin":   # /usr/bin/g++ only looks up the real one, which it cannot do in the sandbox
            gpp, sdk = _said("xcrun", "-f", "clang++"), _said("xcrun", "--show-sdk-path")
            return {"g++": gpp, "extra": ("-isysroot", sdk), "dirs": (os.path.dirname(os.path.dirname(gpp)), sdk)} if gpp and sdk else None
        return {"g++": _which("g++"), "extra": (), "dirs": ()} if _which("g++") else None
    node = _which("node")
    m = re.match(r"v(\d+)", _said(node, "--version")) if node else None
    if not m or int(m[1]) < 18:
        return None
    real = os.path.realpath(node)
    brew = ("/opt/homebrew/opt", "/opt/homebrew/Cellar", *glob.glob("/opt/homebrew/etc/openssl*")) if real.startswith("/opt/homebrew/") else ()
    return {"node": real, "dirs": (os.path.dirname(os.path.dirname(real)), *brew)}


def available() -> list[str]:
    return [k for k in NAMES if tools(k)]


# --- types and signatures ---------------------------------------------------------------------------

_TYPES = {
    "python": {"int": "int", "long": "int", "float": "float", "str": "str", "bool": "bool"},
    "java": {"int": "int", "long": "long", "float": "double", "str": "String", "bool": "boolean"},
    "cpp": {"int": "int", "long": "long long", "float": "double", "str": "string", "bool": "bool"},
    "javascript": {"int": "number", "long": "number", "float": "number", "str": "string", "bool": "boolean"},
}


def type_name(t: str, lang: str) -> str:
    if not t.endswith("[]"):
        return _TYPES[lang][t]
    inner = type_name(t[:-2], lang)
    return f"list[{inner}]" if lang == "python" else f"vector<{inner}>" if lang == "cpp" else f"{inner}[]"


def _wide(p, name: str, t: str) -> str:
    """`int`, or `long` where the numbers of this problem do not fit into 32 bits."""
    return t.replace("int", "long") if name in getattr(p, "WIDE", ()) else t


def params(p) -> list[tuple[str, str]]:
    return [(n, _wide(p, n, t)) for n, t in p.PARAMS]


def returns(p) -> str:
    return _wide(p, "return", p.RETURNS)


def signature(p, lang: str) -> str:
    args, back = params(p), type_name(returns(p), lang)
    if lang == "python":
        return "def solution(%s) -> %s:" % (", ".join(f"{n}: {type_name(t, lang)}" for n, t in args), back)
    if lang == "java":
        return "public %s solution(%s)" % (back, ", ".join(f"{type_name(t, lang)} {n}" for n, t in args))
    if lang == "cpp":
        return "%s solution(%s)" % (back, ", ".join(f"{type_name(t, lang)}{'&' if t.endswith('[]') or t == 'str' else ''} {n}" for n, t in args))
    return "function solution(%s)" % ", ".join(n for n, _ in args)


CPP_HEAD = "#include <bits/stdc++.h>\nusing namespace std;\n"


def starter(p, lang: str, how: str) -> str:
    """What the editor holds when a question opens (Python's is in test_bank.py)."""
    if how == "stdin":
        return {"java": "import java.io.*;\nimport java.util.*;\n\npublic class Main {\n    public static void main(String[] args) throws IOException {\n"
                        "        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));\n        \n    }\n}\n",
                "cpp": CPP_HEAD + "\nint main() {\n    \n}\n",
                "javascript": 'const lines = require("fs").readFileSync(0, "utf8").split("\\n");\n\n'}[lang]
    if lang == "java":
        return f"import java.util.*;\n\nclass Solution {{\n    {signature(p, lang)} {{\n        \n    }}\n}}\n"
    if lang == "cpp":
        return f"{CPP_HEAD}\n{signature(p, lang)} {{\n    \n}}\n"
    doc = "".join(f" * @param {{{type_name(t, lang)}}} {n}\n" for n, t in params(p))
    return f"/**\n{doc} * @returns {{{type_name(returns(p), lang)}}}\n */\n{signature(p, lang)} {{\n    \n}}\n"


def literal(v, lang: str) -> str:
    """A value as the learner's language writes it, near enough: true and "text" outside Python."""
    return repr(v) if lang == "python" else json.dumps(v, ensure_ascii=False)


# --- reading the arguments --------------------------------------------------------------------------

def _java_read(args) -> list[str]:
    out = []
    one = {"int": "Integer.parseInt({}.trim())", "long": "Long.parseLong({}.trim())", "float": "Double.parseDouble({}.trim())", "str": "{}", "bool": '{}.trim().equals("true")'}
    many = {"int": ".mapToInt(Integer::parseInt)", "long": ".mapToLong(Long::parseLong)", "float": ".mapToDouble(Double::parseDouble)"}
    for n, t in args:
        kind, base = type_name(t, "java"), t.replace("[]", "")
        numbers = f'Arrays.stream(in.readLine().split(" ")).filter(word -> !word.isEmpty()){many.get(base, "")}.toArray()'
        if t.endswith("[][]"):
            out += [f'{kind} {n} = new {type_name(base, "java")}[Integer.parseInt(in.readLine().split(" ")[0])][];', f"for (int rowNo = 0; rowNo < {n}.length; rowNo++) {n}[rowNo] = {numbers};"]
        elif t == "str[]":
            out += [f"String[] {n} = new String[Integer.parseInt(in.readLine().trim())];", f"for (int lineNo = 0; lineNo < {n}.length; lineNo++) {n}[lineNo] = in.readLine();"]
        elif t.endswith("[]"):
            out += ["in.readLine();   // how many numbers follow", f"{kind} {n} = {numbers};"]
        else:
            out.append(f"{kind} {n} = {one[t].format('in.readLine()')};")
    return out


def _cpp_read(args) -> list[str]:
    out = []
    for at, (n, t) in enumerate(args):
        # text is read line by line, so the line ends before it have to be used up
        end = "cin.ignore(numeric_limits<streamsize>::max(), '\\n');" if any(x.startswith("str") for _, x in args[at + 1:]) else ""
        kind, count = type_name(t, "cpp"), f"{n}Count"
        if t.endswith("[][]"):
            out += [f"int {count}, {n}Columns;", f"cin >> {count} >> {n}Columns;", f"{kind} {n}({count}, {type_name(t[:-2], 'cpp')}({n}Columns));", f"for (auto& row : {n}) for (auto& x : row) cin >> x;", end]
        elif t == "str[]":
            out += [f"int {count};", f"cin >> {count};", "cin.ignore(numeric_limits<streamsize>::max(), '\\n');", f"vector<string> {n}({count});", f"for (auto& x : {n}) getline(cin, x);"]
        elif t.endswith("[]"):
            out += [f"int {count};", f"cin >> {count};", end, f"{kind} {n}({count});", f"for (auto& x : {n}) cin >> x;", end]
        elif t == "str":
            out += [f"string {n};", f"getline(cin, {n});"]
        elif t == "bool":
            out += [f"string {n}Text;", f"cin >> {n}Text;", f'bool {n} = {n}Text == "true";', end]
        else:
            out += [f"{kind} {n};", f"cin >> {n};", end]
    return [x for x in out if x]


def _js_read(args) -> list[str]:
    out = ["let at = 0;"]
    for n, t in args:
        if t.endswith("[][]"):
            out += [f'const {n}Count = Number(lines[at++].split(" ")[0]);', f'const {n} = lines.slice(at, at + {n}Count).map(line => line.split(" ").map(Number));', f"at += {n}Count;"]
        elif t == "str[]":
            out += [f"const {n}Count = Number(lines[at++]);", f"const {n} = lines.slice(at, at + {n}Count);", f"at += {n}Count;"]
        elif t.endswith("[]"):
            out += ["at++;   // how many numbers follow", f'const {n} = lines[at++].split(" ").filter(Boolean).map(Number);']
        else:
            out.append(f"const {n} = " + {"str": "lines[at++]", "bool": 'lines[at++] === "true"'}.get(t, "Number(lines[at++])") + ";")
    return out


def _shown(p, lang: str) -> list[str]:
    """The lines that print what `solution` returns, as a program must."""
    t, call = p.RETURNS, f"solution({', '.join(n for n, _ in p.PARAMS)})"
    if lang == "java":
        call = "new Solution()." + call
        row = 'System.out.println(Arrays.stream({}).mapToObj(String::valueOf).collect(Collectors.joining(" ")));'
        return ([f"for ({type_name(returns(p)[:-2], lang)} row : {call}) {row.format('row')}"] if t.endswith("[][]") else [f'System.out.println(String.join("\\n", {call}));'] if t == "str[]"
                else [row.format(call)] if t.endswith("[]") else [f"System.out.println({call});"])
    if lang == "cpp":
        sep, line = '"\\n"', 'for (size_t k = 0; k < {0}.size(); k++) cout << (k ? {1} : "") << {0}[k];'
        if t.endswith("[][]"):
            return ["cout << setprecision(10);", f"for (auto& row : {call}) {{", "    " + line.format("row", '" "'), f"    cout << {sep};", "}"]
        if t.endswith("[]"):
            return ["cout << setprecision(10);", f"auto result = {call};", line.format("result", sep if t == "str[]" else '" "'), f"cout << {sep};"]
        return [f"cout << {'boolalpha << ' if t == 'bool' else 'setprecision(10) << ' if t == 'float' else ''}{call} << {sep};"]
    return [f'for (const row of {call}) console.log(row.join(" "));' if t.endswith("[][]") else f'console.log({call}.join("\\n"));' if t == "str[]"
            else f'console.log({call}.join(" "));' if t.endswith("[]") else f"console.log({call});"]


def _indent(lines: list[str], by: int) -> str:
    return "".join(" " * by + x + "\n" for x in lines)


def program(p, lang: str, answer: str) -> str:
    """A function `solution` as a whole program that reads the input and prints."""
    if lang == "java":
        body = re.sub(r"^import .*\n", "", answer, flags=re.M).strip("\n")
        return ("import java.io.*;\nimport java.util.*;\nimport java.util.stream.*;\n\npublic class Main {\n    public static void main(String[] args) throws IOException {\n"
                "        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));\n" + _indent(_java_read(params(p)) + _shown(p, lang), 8) + "    }\n}\n\n" + body + "\n")
    if lang == "cpp":
        return answer.rstrip() + "\n\nint main() {\n    ios::sync_with_stdio(false);\n    cin.tie(nullptr);\n" + _indent(_cpp_read(params(p)) + _shown(p, lang), 4) + "}\n"
    return answer.rstrip() + '\n\nconst lines = require("fs").readFileSync(0, "utf8").split("\\n");\n' + _indent(_js_read(params(p)) + _shown(p, lang), 0)


# --- running ----------------------------------------------------------------------------------------

# the returned value goes to a file as JSON, so what the learner prints for themselves cannot disturb it
_JAVA_JSON = """
    static void put(StringBuilder s, Object v) {
        if (v == null) s.append("null");
        else if (v.getClass().isArray()) {
            s.append('[');
            for (int i = 0; i < java.lang.reflect.Array.getLength(v); i++) { if (i > 0) s.append(','); put(s, java.lang.reflect.Array.get(v, i)); }
            s.append(']');
        } else if (v instanceof String t) {
            s.append('"');
            for (char c : t.toCharArray()) if (c < 32 || c == '"' || c == '\\\\' || c > 126) s.append(String.format("\\\\u%04x", (int) c)); else s.append(c);
            s.append('"');
        } else s.append(v);
    }
"""
_CPP_JSON = """
namespace ek {
void put(ostream& s, bool v) { s << (v ? "true" : "false"); }
void put(ostream& s, int v) { s << v; }
void put(ostream& s, long long v) { s << v; }
void put(ostream& s, double v) { if (isnan(v)) s << "NaN"; else if (isinf(v)) s << (v > 0 ? "Infinity" : "-Infinity"); else s << setprecision(17) << v; }
void put(ostream& s, const string& v) {
    s << '"';
    for (unsigned char c : v) if (c < 32 || c == '"' || c == '\\\\') { char b[8]; snprintf(b, 8, "\\\\u%04x", c); s << b; } else s << c;
    s << '"';
}
template <class T> void put(ostream& s, const vector<T>& v) {
    s << '[';
    for (size_t i = 0; i < v.size(); i++) { if (i) s << ','; put(s, (T) v[i]); }
    s << ']';
}
}
"""
# clang on a Mac has no such header, but every example on the platforms uses it
_BITS = "".join(f"#include <{h}>\n" for h in (
    "algorithm array bitset cassert cctype chrono climits cmath cstdint cstdio cstdlib cstring deque functional iomanip iostream "
    "iterator limits list map memory numeric optional queue random regex set sstream stack stdexcept string string_view tuple "
    "unordered_map unordered_set utility variant vector").split())


def plan(lang: str, how: str, p, answer: str) -> dict:
    """What run_cases needs for an answer that is not Python: files, how to build, how to start, and
    what the sandbox must let it read. `{out}` in `argv` is the file for the returned value."""
    t = tools(lang)
    args, call = (params(p), f"solution({', '.join(n for n, _ in p.PARAMS)})") if how == "function" else ([], "")
    if lang == "java":
        run = [t["java"], "-Xmx256m", "-Xss32m", "-XX:+UseSerialGC", "-XX:-UsePerfData", "-cp", "."]
        build = [t["javac"], "-J-Xmx256m", "-J-XX:+UseSerialGC", "-J-XX:TieredStopAtLevel=1", "-J-XX:-UsePerfData", "-encoding", "UTF-8", "-nowarn", "-d", "."]
        if how == "function":
            call_main = ("import java.io.*;\nimport java.util.*;\n\nclass EkMain {" + _JAVA_JSON + "    public static void main(String[] args) throws Exception {\n"
                         "        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));\n" + _indent(_java_read(args), 8)
                         + f"        var result = new Solution().{call};\n        StringBuilder s = new StringBuilder();\n        put(s, result);\n"
                         "        try (Writer w = new FileWriter(args[0])) { w.write(s.toString()); }\n    }\n}\n")
            return {"files": {"Solution.java": answer, "EkMain.java": call_main}, "build": [*build, "Solution.java", "EkMain.java"], "argv": [*run, "EkMain", "{out}"], "dirs": t["dirs"]}
        public = re.search(r"\bpublic\s+(?:final\s+)?class\s+(\w+)", answer)
        before = re.split(r"\bvoid\s+main\s*\(", answer)[0]
        main = (re.findall(r"^\s*(?:(?:public|final|abstract)\s+)*class\s+(\w+)", before, flags=re.M) or ["Main"])[-1]
        name = f"{public[1] if public else 'Main'}.java"
        return {"files": {name: answer}, "build": [*build, name], "argv": [*run, main], "dirs": t["dirs"]}
    if lang == "cpp":
        files = {"solution.cpp": answer}
        if how == "function":
            files["ek_main.cpp"] = ('#include "solution.cpp"\n#include <bits/stdc++.h>\nusing namespace std;\n' + _CPP_JSON + "\nint main(int, char** argv) {\n    ios::sync_with_stdio(false);\n"
                                    + _indent(_cpp_read(args), 4) + f"    auto result = {call};\n    ofstream out(argv[1]);\n    ek::put(out, result);\n}}\n")
        if sys.platform == "darwin":
            files["bits/stdc++.h"] = _BITS + "#include <fstream>\n"
        source = "ek_main.cpp" if how == "function" else "solution.cpp"
        return {"files": files, "build": [t["g++"], *t["extra"], "-std=c++17", "-O2", "-w", "-I.", "-o", "answer", source],
                "argv": ["./answer", *(["{out}"] if how == "function" else [])], "dirs": t["dirs"], "memory": 512}
    tail = "" if how == "stdin" else ('\n;{ const fs = process.getBuiltinModule ? process.getBuiltinModule("fs") : require("fs"), lines = fs.readFileSync(0, "utf8").split("\\n");\n'
                                      + _indent(_js_read(args), 2) + f"  fs.writeFileSync(process.argv[2], JSON.stringify({call}) ?? \"null\");\n}}\n")
    return {"files": {"solution.js": answer + tail}, "build": [], "argv": [t["node"], "--stack-size=3900", "--max-old-space-size=384", "solution.js", *(["{out}"] if how == "function" else [])], "dirs": t["dirs"]}


def clean_error(text: str, lang: str) -> str:
    """An error without our own files, the folder of the run and the language's insides."""
    if lang == "cpp":   # what our own file says about a wrong signature adds nothing to their first error
        kept = re.split(r"^(?:\./)?ek_main\.cpp:.*(?:\n|$)", text, flags=re.M)
        text = kept[0].strip() or "`solution` does not have the parameters or the return type the question asks for.\n" + text
    text = re.sub(r"(?:file://)?/[^\s:\"'()]*/(?=(?:\w+\.(?:java|js|cpp)))", "", text.strip())
    drop = {"java": r"^\s+at (?:EkMain|java\.|jdk\.)|^Picked up |^\d+ errors?$", "cpp": r"^In file included from ek_main|^\d+ errors? generated",
            "javascript": r"\(?node:internal|^Node\.js v|^\s+at (?:Object|Module)\.<anonymous>"}[lang]
    lines = [x for x in text.split("\n") if not re.search(drop, x)]
    return "\n".join(lines).strip()[:2000]
