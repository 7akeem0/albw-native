#!/usr/bin/env python3
"""Tripwire for code-page conversions in C sources (host suite scripts_and_metadata).

ALBW.exe's manifest (windows/albw.manifest) sets the active code page to UTF-8, so CP_ACP and CP_THREAD_ACP
(and CP_OEMCP) resolve to CP_UTF8 (65001) on Windows 10 1903 and later. For CP_UTF8, WideCharToMultiByte must get NULL for
lpDefaultChar and lpUsedDefaultChar and only 0 or WC_ERR_INVALID_CHARS as flags, and MultiByteToWideChar only
0 or MB_ERR_INVALID_CHARS; anything else fails the call (ERROR_INVALID_PARAMETER / ERROR_INVALID_FLAGS).

A call fails this test when its code page can resolve to UTF-8 (CP_ACP, CP_THREAD_ACP, CP_UTF8, 65001, or a
variable) and it passes such an argument. A variable code page is accepted only where it cannot be UTF-8: in the
else-arm of a "<var> == CP_UTF8 ? ... : <call>" holding the call whose condition is that comparison alone (not
"ok && <var> == CP_UTF8 ? ..."), or as the statement of an "if (<var> != CP_UTF8)" or inside its braced block,
and only while nothing between the test and the call assigns the variable or declares another of its name.
Only the code between the guard and the call is looked at: an assignment after the call inside an enclosing loop
is not seen. This is a tripwire for the patterns in this tree, not a C parser.

A WideCharToMultiByte given CP_ACP, CP_OEMCP or CP_THREAD_ACP directly fails the test whatever its flags: on
Windows before 1903 it runs in the legacy code page and needs WC_NO_BEST_FIT_CHARS, which UTF-8 refuses, so the
call must pick CP_UTF8 or a code page tested against CP_UTF8 (GetACP()).

A WideCharToMultiByte that cannot run as UTF-8 (a legacy ANSI code page: Windows before 1903, or a guarded
branch) must pass WC_NO_BEST_FIT_CHARS: without it, characters the code page lacks are replaced by look-alikes and
lpUsedDefaultChar stays FALSE (CP1252: fullwidth full stops and reverse solidus become ".." and a backslash),
so a name is taken for another one (Codex review 3, PR #180).

Usage: win_codepage_test.py [FILE ...]   (default: every tracked *.c / *.h / *.cpp file that names either
function). Selftest: win_codepage_test.py --selftest.
"""
import re
import subprocess
import sys

FUNCS = ('WideCharToMultiByte', 'MultiByteToWideChar')
UTF8_CAPABLE = {'CP_ACP', 'CP_OEMCP', 'CP_THREAD_ACP', 'CP_UTF8', '65001', '0', '1', '3'}   # CP_ACP 0, CP_OEMCP 1, CP_THREAD_ACP 3
ACP_DYNAMIC = {'CP_ACP', 'CP_OEMCP', 'CP_THREAD_ACP', '0', '1', '3'}
OTHER_LITERAL = re.compile(r'^\d+$')
# NULL, 0 or nullptr, bare or cast to a pointer type, in any spacing and parentheses (matched with no whitespace)
NULLISH = re.compile(r'^\(*(?:\((?:const)?[A-Za-z_]\w*\**\))?(?:NULL|0|nullptr)\)*$')
# keywords a call can follow in a statement (anything else before the name makes it a declaration)
CALL_PREFIX = {'return', 'else', 'do', 'case'}
OK_FLAGS = {
    'WideCharToMultiByte': {'0', 'WC_ERR_INVALID_CHARS'},
    'MultiByteToWideChar': {'0', 'MB_ERR_INVALID_CHARS'},
}


def strip_comments(src):
    """Blank out comments and string / char literals, keeping offsets."""
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if src.startswith('/*', i):
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r'[^\n]', ' ', src[i:j]))
            i = j
        elif src.startswith('//', i):
            j = src.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif c in '"\'':
            j = i + 1
            while j < n and src[j] != c:
                j += 2 if src[j] == '\\' else 1
            j = min(j + 1, n)
            out.append(c + ' ' * (j - i - 2) + c if j - i >= 2 else src[i:j])
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def split_args(text, start):
    """text[start] is '('. Returns (args, end) with args split at top-level commas."""
    depth, args, cur, i = 0, [], [], start
    while i < len(text):
        c = text[i]
        if c in '([{':
            depth += 1
            if depth > 1:
                cur.append(c)
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                args.append(''.join(cur).strip())
                return args, i
            cur.append(c)
        elif c == ',' and depth == 1:
            args.append(''.join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    return None, i


def norm(a):
    return re.sub(r'\s+', ' ', a).strip()


def statement_before(text, pos):
    """The statement text from its start up to pos."""
    k = max(text.rfind(';', 0, pos), text.rfind('{', 0, pos), text.rfind('}', 0, pos))
    return text[k + 1:pos]


def whole_condition(stmt, start):
    """stmt[start:] begins a ternary's condition that is the comparison alone: before it is the start of the
    statement, an assignment, an opening parenthesis, a comma, ?, : or return. After && or || (which bind tighter
    than ?:) the comparison is only part of the condition (Codex re-review 4, PR #180)."""
    head = stmt[:start].rstrip()
    if not head or head.endswith(('(', ',', '?', ':')) or re.search(r'\breturn$', head):
        return True
    return head.endswith('=') and not re.search(r'[=!<>]=$', head)


# keywords that can stand before a variable without declaring it ("return cp;")
NOT_TYPES = {'return', 'case', 'else', 'do', 'sizeof', 'goto'}


def cp_changed(seg, cp):
    """seg (the code between a guard's test and the call) may change what cp holds: it assigns cp (=, op=, ++, --),
    passes its address, or declares a variable of that name (shadowing it). Errs on the side of "changed"
    (Codex review 3, PR #180)."""
    c = re.escape(cp)
    if re.search(r'\b' + c + r'\s*(?:[-+*/%&|^]|<<|>>)?=(?!=)', seg):
        return True
    if re.search(r'(?:\+\+|--)\s*' + c + r'\b|\b' + c + r'\s*(?:\+\+|--)|&\s*' + c + r'\b', seg):
        return True
    for d in re.finditer(r'\b([A-Za-z_]\w*)[\s*]+' + c + r'\s*[=;,\[)]', seg):
        if d.group(1) not in NOT_TYPES:
            return True
    # a later name in a declaration list ("UINT a, cp;", "int x = 1, *cp = p;")
    if re.search(r',[\s*]*' + c + r'\s*[=;\[]', seg):
        return True
    return False


def in_else_arm(stmt, cp):
    """The end of stmt (the call) is in the else-arm of a "<cp> == CP_UTF8 ? a : b" ternary of stmt."""
    for g in re.finditer(r'\b' + re.escape(cp) + r'\s*==\s*CP_UTF8\s*\?', stmt):
        if not whole_condition(stmt, g.start()):
            continue
        depth, nested, arm = 0, 0, False
        for c in stmt[g.end():]:
            if c in '([{':
                depth += 1
            elif c in ')]}':
                depth -= 1
                if depth < 0:
                    break          # the group holding the ternary closed before the call
            elif depth == 0 and c == '?':
                nested += 1
            elif depth == 0 and c == ':':
                if nested:
                    nested -= 1
                else:
                    arm = True
            elif depth == 0 and c == ',' and arm:
                arm = False        # the else-arm ended: the call is the next argument
                break
        else:
            if arm and not cp_changed(stmt[g.end():], cp):
                return True
    return False


def in_guarded_block(text, pos, guard_re, cp):
    """pos is inside a braced block (at any depth) whose opening brace follows an "if (<cp> != CP_UTF8)", and cp is
    not changed between that brace and pos."""
    depth = 0
    for i in range(pos - 1, -1, -1):
        c = text[i]
        if c == '}':
            depth += 1
        elif c == '{':
            if depth:
                depth -= 1
            elif re.fullmatch(guard_re, statement_before(text, i)):
                return not cp_changed(text[i + 1:pos], cp)
    return False


def check_source(name, src):
    bad = []
    text = strip_comments(src)
    for m in re.finditer(r'\b(' + '|'.join(FUNCS) + r')\s*\(', text):
        func = m.group(1)
        before = text[:m.start()]
        prev = re.search(r'([A-Za-z_]\w*)\s*$', before)
        if prev and prev.group(1) not in CALL_PREFIX:
            continue   # a declaration (int __stdcall WideCharToMultiByte(...)), not a call
        args, _ = split_args(text, m.end() - 1)
        line = src.count('\n', 0, m.start()) + 1
        want = 8 if func == 'WideCharToMultiByte' else 6
        if not args or len(args) != want:
            bad.append(f'{name}:{line}: {func} call with {len(args) if args else "?"} arguments, want {want}')
            continue
        cp = norm(args[0])
        if cp in UTF8_CAPABLE:
            can_be_utf8 = True
        elif OTHER_LITERAL.match(cp):
            can_be_utf8 = False
        else:
            stmt = statement_before(text, m.start())
            guard_re = r'\s*(?:else\s+)?if\s*\(\s*' + re.escape(cp) + r'\s*!=\s*CP_UTF8\s*\)\s*'
            guard = re.fullmatch(guard_re, stmt) or in_guarded_block(text, m.start(), guard_re, cp)
            can_be_utf8 = not (guard or in_else_arm(stmt, cp))
        if not can_be_utf8:
            if func == 'WideCharToMultiByte' and not re.search(r'\bWC_NO_BEST_FIT_CHARS\b', args[1]):
                bad.append(f'{name}:{line}: {func}({cp}, ...) runs in a legacy code page without WC_NO_BEST_FIT_CHARS '
                           f'(flags {norm(args[1])}): best-fit look-alikes are not reported as lossy')
            continue
        problems = []
        flags = norm(args[1])
        if flags not in OK_FLAGS[func]:
            problems.append(f'flags {flags}')
        if func == 'WideCharToMultiByte':
            for idx, what in ((6, 'lpDefaultChar'), (7, 'lpUsedDefaultChar')):
                if not NULLISH.match(re.sub(r'\s+', '', args[idx])):
                    problems.append(f'{what} {norm(args[idx])}')
        if func == 'WideCharToMultiByte' and cp in ACP_DYNAMIC:
            problems.append('a dynamic code page (legacy on Windows before 1903, where look-alikes need '
                            'WC_NO_BEST_FIT_CHARS; pick CP_UTF8 or a GetACP() result tested against CP_UTF8)')
        if problems:
            bad.append(f'{name}:{line}: {func}({cp}, ...) can run as CP_UTF8 (UTF-8 active code page) but passes '
                       + ', '.join(problems) + ' (must be NULL / 0 / *_ERR_INVALID_CHARS for UTF-8)')
    return bad


def selftest():
    cases = [
        ('WideCharToMultiByte(CP_ACP, 0, w, n, s, k, NULL, &lossy);', 1),
        ('WideCharToMultiByte(CP_UTF8, 0, w, -1, s, k, NULL, NULL);', 0),
        ('WideCharToMultiByte(65001, WC_NO_BEST_FIT_CHARS, w, -1, s, k, NULL, NULL);', 1),
        ('WideCharToMultiByte(1252, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy);', 0),
        # Codex review 3 (PR #180): a legacy code page without WC_NO_BEST_FIT_CHARS takes look-alikes as exact
        ('WideCharToMultiByte(1252, 0, w, n, s, k, "?", &lossy);', 1),
        ('WideCharToMultiByte(932, WC_COMPOSITECHECK, w, n, s, k, NULL, &lossy);', 1),
        ('WideCharToMultiByte(1252, WC_COMPOSITECHECK | WC_NO_BEST_FIT_CHARS, w, n, s, k, NULL, &lossy);', 0),
        ('int nl = acp == CP_UTF8 ? WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, w, n, s, k, NULL, NULL)\n'
         '                        : WideCharToMultiByte(acp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('if (cp != CP_UTF8) WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('MultiByteToWideChar(1252, 0, s, -1, w, k);', 0),
        ('WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('int nl = acp == CP_UTF8 ? WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, w, n, s, k, NULL, NULL)\n'
         '                        : WideCharToMultiByte(acp, WC_NO_BEST_FIT_CHARS, w, n, s, k, NULL, &lossy);', 0),
        ('int nl = acp == CP_UTF8 ? WideCharToMultiByte(acp, 0, w, n, s, k, NULL, &lossy) : 0;', 1),
        ('MultiByteToWideChar(CP_ACP, MB_PRECOMPOSED, s, -1, w, k);', 1),
        ('MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, w, k);', 0),
        ('/* WideCharToMultiByte(CP_ACP, 0, w, n, s, k, NULL, &lossy) */', 0),
        ('int __stdcall WideCharToMultiByte(unsigned cp, unsigned long f, const wchar_t *w, int n, char *s, int k,'
         ' const char *d, int *used);', 0),
        # Codex F7 (PR #180): a call after else is a call; a ternary closed before the call does not guard it; nor
        # does one whose else-arm ended at a comma; an if (cp != CP_UTF8) guard does; a cast NULL is NULL
        ('if (ok) foo(); else WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('int n = (cp == CP_UTF8 ? 1 : 2) + WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('g(cp == CP_UTF8 ? 0 : 1, WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy));', 1),
        ('int nl = cp == CP_UTF8 ? f(1, 2) : WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, NULL, &lossy);', 0),
        ('int nl = cp == CP_UTF8 ? f(1, 2) : (k > 0 ? WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, NULL, &lossy) : 0);', 0),
        ('if (cp != CP_UTF8) WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy);', 0),
        ('if (cp != CP_UTF8) x = 1; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy);', 1),
        ('WideCharToMultiByte(CP_UTF8, 0, w, -1, s, k, NULL, (BOOL*)0);', 0),
        ('WideCharToMultiByte(CP_UTF8, 0, w, -1, s, k, (const char*)NULL, ( LPBOOL ) 0);', 0),
        # Codex re-review 4 (PR #180): "ok && cp == CP_UTF8 ? ..." is "(ok && cp == CP_UTF8) ? ...": with ok false the
        # else-arm runs as UTF-8; a call in a braced block of an if (cp != CP_UTF8) is guarded, after the block not
        ('int r = ok && cp == CP_UTF8 ? 0 : WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('int r = (ok && cp == CP_UTF8) ? 0 : WideCharToMultiByte(cp, 0, w, n, s, k, NULL, &lossy);', 1),
        ('if (cp != CP_UTF8) { WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }', 0),
        ('if (cp != CP_UTF8) {\n    x = 1;\n    if (x) { n = WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }\n}', 0),
        ('if (cp != CP_UTF8) { x = 1; } WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy);', 1),
        ('if (ok) { WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }', 1),
        # Codex review 3 (PR #180): a guard holds only while the variable is the one it tested: assigned (=, op=,
        # ++ / --, its address passed) or declared again (shadowed) between the guard and the call, it guards nothing
        ('if (cp != CP_UTF8) { cp = CP_UTF8; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }',
         1),
        ('if (cp != CP_UTF8) { UINT cp = CP_UTF8; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy);'
         ' }', 1),
        ('if (cp != CP_UTF8) {\n    if (x) {\n        unsigned int cp = GetACP();\n'
         '        n = WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy);\n    }\n}', 1),
        ('if (cp != CP_UTF8) { cp += 1; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }', 1),
        ('if (cp != CP_UTF8) { ++cp; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }', 1),
        ('if (cp != CP_UTF8) { get_cp(&cp); WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }',
         1),
        ('int nl = cp == CP_UTF8 ? 0 : (cp = CP_UTF8, WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?",'
         ' &lossy));', 1),
        ('if (cp != CP_UTF8) { if (cp == 1252 || cp <= 3) x = cp; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s,'
         ' k, "?", &lossy); }', 0),
        # checker round 4 (PR #180): CP_ACP itself is legacy before 1903 whatever its flags; a shadowing name later
        # in a declaration list
        ('WideCharToMultiByte(CP_ACP, 0, w, -1, s, k, NULL, NULL);', 1),
        ('WideCharToMultiByte(CP_THREAD_ACP, WC_ERR_INVALID_CHARS, w, -1, s, k, NULL, NULL);', 1),
        ('if (cp != CP_UTF8) { UINT a, cp; WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?", &lossy); }',
         1),
        ('if (cp != CP_UTF8) { int cpx = 1; f(cpx, cp); WideCharToMultiByte(cp, WC_NO_BEST_FIT_CHARS, w, n, s, k, "?",'
         ' &lossy); }', 0),
    ]
    fails = 0
    for src, want in cases:
        got = len(check_source('selftest', src))
        if got != want:
            print(f'win_codepage_test selftest: {got} findings, want {want}: {src}', file=sys.stderr)
            fails += 1
    return fails


def main(argv):
    if argv[1:] == ['--selftest']:
        return 1 if selftest() else 0
    if selftest():
        return 1
    files = argv[1:]
    if not files:
        out = subprocess.run(['git', 'grep', '-lE', '|'.join(FUNCS), '--', '*.c', '*.h', '*.cpp'],
                             capture_output=True, text=True)
        if out.returncode not in (0, 1):
            print('win_codepage_test: git grep failed: ' + out.stderr, file=sys.stderr)
            return 1
        files = out.stdout.split()
    bad = []
    for f in files:
        with open(f, encoding='utf-8', errors='replace') as fh:
            bad += check_source(f, fh.read())
    if bad:
        print('\n'.join(bad), file=sys.stderr)
        return 1
    print(f'win_codepage_test: ok ({len(files)} files with code-page conversions)')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
