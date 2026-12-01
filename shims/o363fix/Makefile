CC := x86_64-w64-mingw32-gcc
OUT := ../../src-tauri/resources/o363fix.dll

all: $(OUT)

# Freestanding DLL: no CRT, no imports (kernel32 is located through the PEB at runtime).
$(OUT): o363fix.c
	mkdir -p $(dir $(OUT))
	$(CC) -shared -O2 -Wall -Wextra -ffreestanding -fno-stack-protector -nostdlib -nostartfiles \
		-Wl,--entry,DllEntry -o $(OUT) o363fix.c -s

# Same result with clang + lld when MinGW is not installed.
clang:
	clang --target=x86_64-pc-windows-msvc -O2 -Wall -Wextra -ffreestanding -fno-stack-protector \
		-mno-stack-arg-probe -nostdlib -fuse-ld=lld -shared -Wl,/entry:DllEntry -Wl,/nodefaultlib \
		-o $(OUT) o363fix.c
	rm -f $(OUT:.dll=.lib) $(OUT:.dll=.exp)

clean:
	rm -f $(OUT)
