/* x64 WinRT regression: Windows.Web.Http activation via combase + RoTransformError stub patch.
 * Build: x86_64-w64-mingw32-gcc winrt_http_and_rotransform.c -o winrt_http_and_rotransform.exe
 * Run in an Office363 prefix with the updated ole32/ms365shim DLL and registry installed:
 *   winrt_http_and_rotransform.exe              (ole32.dll active, ms365shim.dll passive)
 *   winrt_http_and_rotransform.exe --shim-first (ms365shim.dll active, ole32.dll passive)
 */
#include <windows.h>
#include <stdio.h>
#include <string.h>

typedef void *HS;
typedef struct { void **vt; } Obj;
#define CALL(o, n, type) ((type)((Obj *)(o))->vt[n])
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); return 1; } } while (0)

static const GUID IID_IActivationFactory_ = { 0x00000035, 0x0000, 0x0000, { 0xc0, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x46 } };

typedef HRESULT (WINAPI *pRoInitialize)(int);
typedef HRESULT (WINAPI *pWindowsCreateString)(LPCWSTR, UINT32, HS *);
typedef HRESULT (WINAPI *pWindowsDeleteString)(HS);
typedef HRESULT (WINAPI *pRoGetActivationFactory)(HS, REFIID, void **);
typedef BOOL (WINAPI *pRoTransformError)(HRESULT, HRESULT, HS);
typedef BOOL (WINAPI *pRoTransformErrorW)(HRESULT, HRESULT, UINT32, LPCWSTR);
typedef HRESULT (WINAPI *pActivateInstance)(void *, void **);
typedef ULONG (WINAPI *pRelease)(void *);

/* Resolve combase exports directly, bypassing GetProcAddress/IAT hooks (matches API-set callers). */
static void *raw_export(HMODULE mod, const char *fn)
{
    BYTE *b = (BYTE *)mod;
    IMAGE_NT_HEADERS *nt = (IMAGE_NT_HEADERS *)(b + ((IMAGE_DOS_HEADER *)b)->e_lfanew);
    IMAGE_EXPORT_DIRECTORY *ed = (IMAGE_EXPORT_DIRECTORY *)(b + nt->OptionalHeader.DataDirectory[0].VirtualAddress);
    DWORD *names = (DWORD *)(b + ed->AddressOfNames);
    WORD *ords = (WORD *)(b + ed->AddressOfNameOrdinals);
    DWORD *funcs = (DWORD *)(b + ed->AddressOfFunctions);
    for (DWORD i = 0; i < ed->NumberOfNames; i++) {
        if (strcmp((const char *)(b + names[i]), fn) == 0) return b + funcs[ords[i]];
    }
    return NULL;
}

int main(int argc, char **argv)
{
    int shim_first = (argc > 1 && strcmp(argv[1], "--shim-first") == 0);
    if (shim_first) {
        CHECK(LoadLibraryA("ms365shim.dll"));
        CHECK(LoadLibraryA("ole32.dll"));
    } else {
        CHECK(LoadLibraryA("ole32.dll"));
        CHECK(LoadLibraryA("ms365shim.dll"));
    }

    HMODULE cb = LoadLibraryA("combase.dll");
    CHECK(cb);
    pRoInitialize ro_init = (pRoInitialize)raw_export(cb, "RoInitialize");
    pWindowsCreateString mkstr = (pWindowsCreateString)raw_export(cb, "WindowsCreateString");
    pWindowsDeleteString delstr = (pWindowsDeleteString)raw_export(cb, "WindowsDeleteString");
    pRoGetActivationFactory real_ro = (pRoGetActivationFactory)raw_export(cb, "RoGetActivationFactory");
    pRoTransformError real_tx = (pRoTransformError)raw_export(cb, "RoTransformError");
    pRoTransformErrorW real_txw = (pRoTransformErrorW)raw_export(cb, "RoTransformErrorW");
    CHECK(ro_init && mkstr && delstr && real_ro && real_tx && real_txw);

    /* Verify RoTransformError is already patched on combase load (even before any HTTP activation). */
    CHECK(real_tx((HRESULT)0x80072EFD, (HRESULT)0x80004005, NULL) == FALSE);
    CHECK(real_txw((HRESULT)0x80072EFD, (HRESULT)0x80004005, 4, L"test") == FALSE);

    CHECK(SUCCEEDED(ro_init(1)));

    const WCHAR *classes[] = {
        L"Windows.Web.Http.Filters.HttpBaseProtocolFilter",
        L"Windows.Web.Http.HttpClient",
        L"Windows.Web.Http.HttpMethod",
        L"Windows.Web.Http.HttpRequestMessage",
    };

    for (int i = 0; i < 4; i++) {
        HS hs = NULL;
        void *fac = NULL;
        CHECK(SUCCEEDED(mkstr(classes[i], lstrlenW(classes[i]), &hs)));
        CHECK(SUCCEEDED(real_ro(hs, &IID_IActivationFactory_, &fac)) && fac);
        delstr(hs);
        if (i < 2) {
            void *inst = NULL;
            CHECK(SUCCEEDED(CALL(fac, 6, pActivateInstance)(fac, &inst)) && inst);
            CALL(inst, 2, pRelease)(inst);
        }
        CALL(fac, 2, pRelease)(fac);
    }

    printf("PASS: Windows.Web.Http activation and RoTransformError (%s)\n",
           shim_first ? "ms365shim-first" : "ole32-first");
    return 0;
}
