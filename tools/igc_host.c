/* Linux x86_64: runs the 32-bit granny2.dll decoder natively (compat mode).
   build: gcc -O1 -no-pie -static igc_host.c -o igc_host
   use:   igc_host granny2.dll in.igc width height flags out.rgba */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <signal.h>
#include <ucontext.h>
#include <unistd.h>
#include <sys/personality.h>
static void crash(int sig, siginfo_t *si, void *u) {
    greg_t *g = ((ucontext_t *)u)->uc_mcontext.gregs; char b[200];
    uint32_t *sp = (uint32_t *)(uintptr_t)(uint32_t)g[REG_RSP];
    int n = snprintf(b, sizeof b, "granny2.dll fault %d: eip=%llx addr=%p stack=%x %x %x %x\n", sig,
        (unsigned long long)g[REG_RIP], si->si_addr, sp[0], sp[1], sp[2], sp[3]);
    if (write(2, b, n) < 0) {} _exit(1);
}

static void *map_at(uintptr_t a, size_t n) {
    void *p = mmap((void *)a, n, 7, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    if (p == MAP_FAILED) { fprintf(stderr, "mmap %lx ", (long)a); perror(""); exit(1); }
    return p;
}
static uint8_t *slurp(const char *f, long *n) {
    FILE *h = fopen(f, "rb"); if (!h) { perror(f); exit(1); }
    fseek(h, 0, SEEK_END); *n = ftell(h); rewind(h);
    uint8_t *b = malloc(*n); if (fread(b, 1, *n, h) != (size_t)*n) exit(1);
    fclose(h); return b;
}
static uint32_t u32(const uint8_t *p) { uint32_t v; memcpy(&v, p, 4); return v; }
static void put32(uint8_t *p, uint32_t v) { memcpy(p, &v, 4); }

int main(int argc, char **argv) {
    if (argc != 7) return 2;
    /* ASLR can drop the malloc heap onto our fixed addresses: turn it off */
    int pers = personality(0xffffffff);
    if (!(pers & ADDR_NO_RANDOMIZE) && personality(pers | ADDR_NO_RANDOMIZE) != -1)
        execv("/proc/self/exe", argv);
    stack_t ss = { .ss_sp = malloc(1 << 16), .ss_size = 1 << 16 }; sigaltstack(&ss, 0);
    struct sigaction sa = { .sa_sigaction = crash, .sa_flags = SA_SIGINFO | SA_ONSTACK };
    sigaction(SIGSEGV, &sa, 0); sigaction(SIGILL, &sa, 0); sigaction(SIGTRAP, &sa, 0);
    long dn, in; uint8_t *dll = slurp(argv[1], &dn), *igc = slurp(argv[2], &in);
    uint32_t w = atoi(argv[3]), h = atoi(argv[4]), flags = atoi(argv[5]);

    uint8_t *img = map_at(0x10000000, 0x100000);          /* preferred base: no relocs */
    uint32_t pe = u32(dll + 0x3c), nsec = dll[pe+6] | dll[pe+7] << 8;
    const uint8_t *s = dll + pe + 24 + (dll[pe+20] | dll[pe+21] << 8);
    for (uint32_t i = 0; i < nsec; i++, s += 40)
        memcpy(img + u32(s+12), dll + u32(s+20), u32(s+16));

    uint8_t *low = map_at(0x20000000, 0x100000);          /* stub, args, stack */
    uint8_t *heap = map_at(0x30000000, 0x4000000);        /* DLL allocations */
    uint32_t *heapptr = (uint32_t *)(low + 0x800); *heapptr = 0x30000000;

    /* replace Granny's allocator (needs Windows) with a bump allocator */
    uint8_t alloc[] = {0x8b,0x44,0x24,0x10, 0x83,0xc0,0x3f, 0x83,0xe0,0xc0,
                       0x0f,0xc1,0x05,0x00,0x08,0x00,0x20, 0xc3};
    memcpy(img + 0x41520, alloc, sizeof alloc);
    img[0x415b0] = 0xc3;                                   /* free: no-op */

    uint8_t *src = heap + 0x2000000, *dst = heap + 0x3000000;
    memcpy(src, igc, in);
    uint32_t *args = (uint32_t *)(low + 0x900);
    args[0] = w; args[1] = h; args[2] = flags; args[3] = in;
    args[4] = (uint32_t)(uintptr_t)src;
    args[5] = 0x1007f1b8;                                  /* 4 bytes/px layout */
    args[6] = w * 4;
    args[7] = (uint32_t)(uintptr_t)dst;

    uint8_t *c = low;
    memcpy(c, "\x66\xb8\x2b\x00\x8e\xd8\x8e\xc0", 8); c += 8;   /* ds=es=0x2b */
    for (int i = 7; i >= 0; i--) { *c++ = 0xff; *c++ = 0x35; put32(c, 0x20000900 + 4*i); c += 4; }
    *c++ = 0xb8; put32(c, 0x10062b40); c += 4;             /* _GrannyBinkDecompressTexture@32 */
    *c++ = 0xff; *c++ = 0xd0; *c++ = 0xcb;                 /* call eax; retf */

    static struct __attribute__((packed)) { uint32_t o; uint16_t s; } far = {0x20000000, 0x23};
    static uint64_t oldsp;
    asm volatile("push %%rbp; mov %%rsp,%0; mov $0x200ff000,%%esp; lcalll *%1; mov %0,%%rsp; pop %%rbp"
                 : "+m"(oldsp) : "m"(far)
                 : "rax","rbx","rcx","rdx","rsi","rdi","r8","r9","r10","r11","r12","r13","r14","r15",
                   "xmm0","xmm1","xmm2","xmm3","xmm4","xmm5","xmm6","xmm7","memory","cc");

    FILE *o = fopen(argv[6], "wb"); fwrite(dst, 1, (size_t)w * h * 4, o); fclose(o);
    return 0;
}
