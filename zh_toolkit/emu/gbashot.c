// Headless GBA runner: scripted key presses + PPM screenshots (libmgba).
// usage: gbashot ROM OUTDIR "wait 300; press START 5; wait 60; shot name; ..."
#include <mgba/core/core.h>
#include <mgba/core/config.h>
#include <mgba/core/log.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void nolog(struct mLogger* l, int c, enum mLogLevel lv, const char* f, va_list a) {}
static struct mLogger lg = {.log = nolog};

static int keyid(const char* n) {
    const char* k[] = {"A","B","SELECT","START","RIGHT","LEFT","UP","DOWN","R","L"};
    for (int i = 0; i < 10; i++) if (!strcmp(n, k[i])) return i;
    return -1;
}
int main(int argc, char** argv) {
    if (argc < 4) { fprintf(stderr, "usage: gbashot ROM OUTDIR SCRIPT\n"); return 2; }
    mLogSetDefaultLogger(&lg);
    struct mCore* core = mCoreFind(argv[1]);
    if (!core) { fprintf(stderr, "no core\n"); return 1; }
    core->init(core);
    mCoreInitConfig(core, NULL);
    unsigned w, h; core->desiredVideoDimensions(core, &w, &h);
    color_t* buf = malloc(w * h * sizeof(color_t));
    core->setVideoBuffer(core, buf, w);
    if (!mCoreLoadFile(core, argv[1])) { fprintf(stderr, "load fail\n"); return 1; }
    core->reset(core);
    char* s = strdup(argv[3]); char* save = NULL;
    for (char* cmd = strtok_r(s, ";", &save); cmd; cmd = strtok_r(NULL, ";", &save)) {
        char a[64] = {0}, b[64] = {0}; int n = 0;
        int c = sscanf(cmd, " %63s %63s %d", a, b, &n);
        if (!strcmp(a, "wait")) { int f = atoi(b); for (int i = 0; i < f; i++) core->runFrame(core); }
        else if (!strcmp(a, "press")) {
            int k = keyid(b); if (k < 0) continue; if (c < 3) n = 4;
            core->setKeys(core, 1 << k); for (int i = 0; i < n; i++) core->runFrame(core);
            core->setKeys(core, 0);      for (int i = 0; i < 8; i++) core->runFrame(core);
        } else if (!strcmp(a, "mash")) {
            // mash KEY COUNT EVERY PREFIX : press KEY COUNT times, screenshot every EVERY presses
            char key[32], pre[64]; int cnt, ev;
            if (sscanf(cmd, " mash %31s %d %d %63s", key, &cnt, &ev, pre) == 4) {
                int k = keyid(key);
                for (int i = 0; i < cnt; i++) {
                    core->setKeys(core, 1 << k); for (int j = 0; j < 3; j++) core->runFrame(core);
                    core->setKeys(core, 0);      for (int j = 0; j < 40; j++) core->runFrame(core);
                    if (i % ev == ev - 1) {
                        char p2[512]; snprintf(p2, sizeof p2, "%s/%s%03d.ppm", argv[2], pre, i / ev);
                        FILE* f = fopen(p2, "wb"); fprintf(f, "P6\n%u %u\n255\n", w, h);
                        for (unsigned q = 0; q < w * h; q++) { unsigned v = buf[q]; fputc((v >> 16) & 0xFF, f); fputc((v >> 8) & 0xFF, f); fputc(v & 0xFF, f); }
                        fclose(f);
                    }
                }
            }
        } else if (!strcmp(a, "shot")) {
            char p[512]; snprintf(p, sizeof p, "%s/%s.ppm", argv[2], b);
            FILE* f = fopen(p, "wb"); fprintf(f, "P6\n%u %u\n255\n", w, h);
            for (unsigned i = 0; i < w * h; i++) { unsigned v = buf[i]; fputc((v >> 16) & 0xFF, f); fputc((v >> 8) & 0xFF, f); fputc(v & 0xFF, f); }
            fclose(f);
        }
    }
    core->deinit(core); return 0;
}
