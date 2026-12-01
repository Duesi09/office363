/*
 * o363fix.dll — WinRT activation entry for Office363's Windows.Web.Http stand-ins, plus a
 * replacement for Wine's unimplemented combase!RoTransformError.
 *
 * Why: OneNote's React Native networking module activates Windows.Web.Http classes. The
 * stand-ins live in the ole32 shim, but combase only finds a class through
 * HKLM\Software\Microsoft\WindowsRuntime\ActivatableClassId\<class> (DllPath). Without that
 * registration the activation throws winrt::hresult_class_not_registered on the JavaScript
 * thread; nothing catches it, Office's crash handler runs and Wine continues the deliberate
 * access violation forever: one CPU core at 100% (~10k exceptions/s) while OneNote is open.
 *
 * The registration points here and not at ms365shim.dll: that copy of the ole32 shim stays
 * passive (it detects the active ole32.dll instance), so its function pointers are unset and
 * DllGetActivationFactory would call NULL. This DLL forwards activation to the ole32.dll
 * instance that exports DllGetActivationFactory.
 *
 * After activation succeeds, the module reports the refused request through
 * RoTransformError, a stub in Wine that raises EXCEPTION_WINE_STUB (OneNote exits ~30 s after
 * start). When loaded, this DLL patches the stub with the minimal documented behaviour
 * (nothing to report, return FALSE).
 *
 * Freestanding: no imports, no CRT; kernel32 is found through the PEB.
 */
typedef unsigned char BYTE;
typedef unsigned short WORD;
typedef unsigned int DWORD;
typedef unsigned long long ULONG_PTR;
typedef int BOOL;
typedef long HRESULT;
typedef void *HMODULE;

typedef void *(*pGetProcAddress)(HMODULE, const char *);
typedef HMODULE (*pLoadLibraryA)(const char *);
typedef BOOL (*pVirtualProtect)(void *, ULONG_PTR, DWORD, DWORD *);
typedef BOOL (*pFlushInstructionCache)(void *, const void *, ULONG_PTR);
typedef void (*pOutputDebugStringA)(const char *);

static pGetProcAddress GetProcAddress_;
static pOutputDebugStringA OutputDebugStringA_;

/* ---- replacements ---- */
static BOOL RoTransformError_(HRESULT old_error, HRESULT new_error, void *message)
{
    (void)old_error; (void)new_error; (void)message;
    return 0;
}
static BOOL RoTransformErrorW_(HRESULT old_error, HRESULT new_error, DWORD length, const void *message)
{
    (void)old_error; (void)new_error; (void)length; (void)message;
    return 0;
}

/* ---- helpers ---- */
static int lower(int c) { return (c >= 'A' && c <= 'Z') ? c + 32 : c; }

static HMODULE find_module(const WORD *want)   /* walk PEB->Ldr->InMemoryOrderModuleList */
{
    BYTE *peb;
    __asm__ volatile("movq %%gs:0x60, %0" : "=r"(peb));
    BYTE *ldr = *(BYTE **)(peb + 0x18);
    BYTE *head = ldr + 0x20, *link = *(BYTE **)head;
    for (; link != head; link = *(BYTE **)link) {
        WORD len = *(WORD *)(link + 0x48);                 /* BaseDllName.Length */
        const WORD *name = *(const WORD **)(link + 0x50);  /* BaseDllName.Buffer */
        int i = 0;
        for (; i < len / 2 && want[i]; i++) if (lower(name[i]) != lower(want[i])) break;
        if (i == len / 2 && !want[i]) return *(HMODULE *)(link + 0x20);   /* DllBase */
    }
    return 0;
}

static void *find_export(HMODULE mod, const char *fn)
{
    BYTE *b = (BYTE *)mod;
    DWORD pe = *(DWORD *)(b + 0x3c);
    DWORD rva = *(DWORD *)(b + pe + 24 + 112);             /* export directory */
    if (!rva) return 0;
    DWORD *e = (DWORD *)(b + rva);
    DWORD n = e[6], *names = (DWORD *)(b + e[8]), *funcs = (DWORD *)(b + e[7]);
    WORD *ords = (WORD *)(b + e[9]);
    for (DWORD i = 0; i < n; i++) {
        const char *s = (const char *)(b + names[i]);
        int j = 0;
        while (s[j] && s[j] == fn[j]) j++;
        if (!s[j] && !fn[j]) return b + funcs[ords[i]];
    }
    return 0;
}

static void log_(const char *msg) { if (OutputDebugStringA_) OutputDebugStringA_(msg); }

/* overwrite the start of target with: jmp qword ptr [rip+0]; dq dest */
static int hook(HMODULE k32, void *target, void *dest)
{
    pVirtualProtect vp = (pVirtualProtect)GetProcAddress_(k32, "VirtualProtect");
    pFlushInstructionCache fic = (pFlushInstructionCache)GetProcAddress_(k32, "FlushInstructionCache");
    DWORD old;
    if (!target || !vp || !vp(target, 14, 0x40 /* PAGE_EXECUTE_READWRITE */, &old)) return 0;
    BYTE *p = (BYTE *)target;
    p[0] = 0xff; p[1] = 0x25; p[2] = p[3] = p[4] = p[5] = 0;
    *(ULONG_PTR *)(p + 6) = (ULONG_PTR)dest;
    vp(target, 14, old, &old);
    if (fic) fic((void *)-1, target, 14);
    return 1;
}

static void install(void)
{
    static const WORD k32name[] = { 'k','e','r','n','e','l','3','2','.','d','l','l',0 };
    HMODULE k32 = find_module(k32name);
    if (!k32) return;
    GetProcAddress_ = (pGetProcAddress)find_export(k32, "GetProcAddress");
    pLoadLibraryA load = (pLoadLibraryA)find_export(k32, "LoadLibraryA");
    if (!GetProcAddress_ || !load) return;
    OutputDebugStringA_ = (pOutputDebugStringA)GetProcAddress_(k32, "OutputDebugStringA");

    HMODULE combase = load("combase.dll");
    if (!combase) return;
    if (hook(k32, GetProcAddress_(combase, "RoTransformError"), (void *)RoTransformError_))
        log_("o363fix: combase!RoTransformError replaced");
    if (hook(k32, GetProcAddress_(combase, "RoTransformErrorW"), (void *)RoTransformErrorW_))
        log_("o363fix: combase!RoTransformErrorW replaced");
}

/* The Windows.Web.Http stand-in classes (implemented in Office363's ole32 shim) are registered
 * with this DLL as DllPath, so it is loaded exactly when OneNote's React Native networking module
 * starts — before it can reach RoTransformError. Activation is passed on to the shim's
 * DllGetActivationFactory in the ole32.dll instance that exports it (the active one; the copy
 * installed as ms365shim.dll stays passive and must not be used). */
typedef HRESULT (*pDllGetActivationFactory)(void *, void **);
__declspec(dllexport) HRESULT DllGetActivationFactory(void *cls, void **factory)
{
    static const WORD ole32name[] = { 'o','l','e','3','2','.','d','l','l',0 };
    if (!factory) return (HRESULT)0x80004003L;   /* E_POINTER */
    *factory = 0;
    BYTE *peb;
    __asm__ volatile("movq %%gs:0x60, %0" : "=r"(peb));
    BYTE *ldr = *(BYTE **)(peb + 0x18);
    BYTE *head = ldr + 0x20, *link = *(BYTE **)head;
    for (; link != head; link = *(BYTE **)link) {
        WORD len = *(WORD *)(link + 0x48);
        const WORD *name = *(const WORD **)(link + 0x50);
        int i = 0;
        for (; i < len / 2 && ole32name[i]; i++) if (lower(name[i]) != lower(ole32name[i])) break;
        if (i != len / 2 || ole32name[i]) continue;
        pDllGetActivationFactory f = (pDllGetActivationFactory)find_export(*(HMODULE *)(link + 0x20), "DllGetActivationFactory");
        if (f) return f(cls, factory);
    }
    return (HRESULT)0x80040111L;   /* CLASS_E_CLASSNOTAVAILABLE */
}

BOOL DllEntry(void *inst, DWORD reason, void *reserved)
{
    (void)inst; (void)reserved;
    if (reason == 1 /* DLL_PROCESS_ATTACH */) install();
    return 1;
}
