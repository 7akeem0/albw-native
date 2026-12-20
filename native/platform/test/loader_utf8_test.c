/* windows/loader.c rom_path_resolve (the ALBW_UTF8_BLOCK, extracted by tools/run_host_tests.sh): with the UTF-8
 * manifest (windows/albw.manifest), a rom_path line saved by an older ALBW.exe in the system's ANSI code page is
 * read in that code page when the line as it is names no readable file and its legacy reading does. */
#include <stdio.h>
#include <string.h>

#define ALBW_PATH_MAX 1040
static int fails;
#include "loader_utf8_block.inc"

/* rom_path_resolve's file system and legacy code page, faked: a CP936 / cp1252 mix that knows D0 A1 (CP936 U+5C0F,
 * also UTF-8 U+0421) and E9 (cp1252 U+00E9); any other byte past 0x7F is not in it */
static const char *g_readable[4];
static int fake_readable(const char *path) {
    for (int i = 0; i < 4 && g_readable[i]; i++) if (!strcmp(path, g_readable[i])) return 1;
    return 0;
}
static int fake_legacy(const char *s, char *out, size_t n) {
    size_t k = 0;
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
        const char *put;
        char one[2] = {(char)*p, 0};
        if (p[0] == 0xD0 && p[1] == 0xA1) { put = "\xe5\xb0\x8f"; p++; }
        else if (*p == 0xE9) put = "\xc3\xa9";
        else if (*p < 0x80) put = one;
        else return -1;
        size_t l = strlen(put);
        if (k + l >= n) return -1;
        memcpy(out + k, put, l);
        k += l;
    }
    out[k] = 0;
    return 0;
}
static void resolve(const char *what, const char *line, const char *r0, const char *r1, const char *want) {
    char s[ALBW_PATH_MAX];
    snprintf(s, sizeof s, "%s", line);
    g_readable[0] = r0; g_readable[1] = r1; g_readable[2] = NULL;
    rom_path_resolve(s, sizeof s, fake_readable, fake_legacy);
    if (strcmp(s, want)) {
        printf("FAIL %s: rom_path_resolve gave \"%s\", want \"%s\"\n", what, s, want);
        fails++;
    }
}

int main(void) {
    /* Codex F6 (PR #180): valid UTF-8 does not show a line is UTF-8. The line as it is wins when it names a readable
       file; otherwise its legacy reading, only when that names one; otherwise the line stays as it is */
    const char *amb = "C:/\xd0\xa1/game.3ds", *amb_gbk = "C:/\xe5\xb0\x8f/game.3ds";
    resolve("CP936 line that is also valid UTF-8", amb, amb_gbk, NULL, amb_gbk);
    resolve("the same bytes naming a UTF-8 file", amb, amb, amb_gbk, amb);
    resolve("cp1252 line", "C:/Jos\xe9/game.3ds", "C:/Jos\xc3\xa9/game.3ds", NULL, "C:/Jos\xc3\xa9/game.3ds");
    resolve("UTF-8 line naming a file", "C:/Jos\xc3\xa9/game.3ds", "C:/Jos\xc3\xa9/game.3ds", NULL, "C:/Jos\xc3\xa9/game.3ds");
    resolve("legacy reading names no file", "C:/Jos\xe9/gone.3ds", NULL, NULL, "C:/Jos\xe9/gone.3ds");
    resolve("no legacy reading", "C:/\x81\x30/game.3ds", NULL, NULL, "C:/\x81\x30/game.3ds");
    resolve("empty", "", NULL, NULL, "");
    if (fails) return 1;
    printf("loader_utf8_test: ok\n");
    return 0;
}
