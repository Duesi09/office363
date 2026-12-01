> **Vibecoded:** This project was built with AI-assisted coding.

# Office363

An experimental Linux desktop installer for the original **64-bit Microsoft 365** applications, using **umu-launcher**, **GE-Proton** and Microsoft's **Office Deployment Tool (ODT)**.

Office363 provides a Tauri desktop wizard and a command-line interface for installation, compatibility repairs and desktop launchers. Microsoft Office runs through Wine/Proton without a virtual machine.

## Status

This is a work in progress. Installation and application startup have been tested on Fedora KDE, including Word, Excel, PowerPoint and OneNote. Outlook is included in the installer and launcher detection, but its full workflow has not been validated.

OneNote SharePoint notebook loading has required several compatibility fixes. Notebook contents have loaded successfully, but repeated crashes were subsequently reported. Additional text segmentation and LDAP fixes passed targeted regression tests and a short startup observation. Extended page switching, editing and synchronization still need validation. Do not treat a successful installation as proof that every Office feature works.

Known areas requiring further testing include minimize/restore rendering, keyboard layouts under KDE Wayland/XWayland and school or organization account workflows.

Also tested on CachyOS with Hyprland (XWayland, Swiss German keyboard layout, school account with SharePoint class notebooks): Word, Excel, PowerPoint and OneNote start and idle at well under 1% CPU, OneNote notebooks sync, spell checking works for the installed proofing languages, and AltGr characters and dead keys work.

Known limitations:

- OneNote file printouts (inserted PDFs/documents) are stored as XPS and stay blank: Wine has no XPS rasterization service. Text, ink, images and tables display normally; open printouts in OneNote for the web.
- OneNote's single-line ("simplified") ribbon is built with React Native/WinUI and stays empty under Wine. The installer switches OneNote to the classic ribbon; pin it open once with Ctrl+F1.
- Re-running the installer with an installed app unticked uninstalls that app (Click-to-Run removes every excluded app). The GUI asks before doing that; the CLI refuses unless `--allow-uninstall` is given.

## Features

- Four-step wizard: system checks, configuration, installation logs and desktop integration.
- CLI installation and repair commands.
- Configurable Office edition, update channel, language and excluded applications.
- Automatic downloads of umu-launcher, GE-Proton and ODT.
- Embedded x64 compatibility shims, registry fixes, Selawik fonts and WebView2 setup.
- OneNote/SharePoint compatibility dependencies downloaded from Microsoft and verified with pinned SHA-256 hashes.
- Desktop launchers for installed Word, Excel, PowerPoint, Outlook and OneNote applications.
- Linux package targets: AppImage, RPM and DEB.

The interface and project documentation are in English. New installations default to `en-US`; German Office (`de-DE`) remains selectable.

## Requirements

- An x86-64 Linux desktop with X11 or XWayland support.
- `python3`, `cabextract` and `tar`; `curl` and host `winetricks` are also checked.
- Internet access and sufficient disk space for the runner, Office download and Wine prefix. The Office payload is several gigabytes.
- Your own valid Microsoft 365 license and any account permissions required to access your documents.

A system Wine installation is not required for the runner. The optional Direct2D fix currently uses a compatible system Wine `d2d1.dll` when one is available.

Microsoft Office and Microsoft runtime DLLs are not bundled with this repository. Required downloads remain subject to their respective licenses. Office363 is an independent project and is not affiliated with Microsoft.

## Build and run

Install the GitHub CLI, Node.js/npm, Rust/Cargo and the Linux build dependencies for Tauri v2, including WebKitGTK 4.1 and GTK 3 development libraries.

```bash
gh repo clone amarenyo/office363
cd office363
npm ci
npm run tauri dev
```

Build the frontend:

```bash
npm run build
```

Build the application and Linux packages:

```bash
NO_STRIP=true npm run tauri build
```

`NO_STRIP=true` was required for AppImage packaging on the Fedora test environment. Packages are generated under `src-tauri/target/release/bundle/`.

The compiled CLI is `src-tauri/target/release/office363`:

```bash
./src-tauri/target/release/office363 --help
./src-tauri/target/release/office363 --check
./src-tauri/target/release/office363 --install --lang en-US
./src-tauri/target/release/office363 --repair
./src-tauri/target/release/office363 --create-launchers
```

Supported configuration flags include `--prefix`, `--odt`, `--lang`, `--product`, `--channel` and `--exclude`. Run `--help` for the available values. The GUI supports 64-bit installations; 32-bit installations are not a supported target.

Repair updates compatibility components in the selected prefix. Close Office before repairing; repair stops that prefix's Wine server. Back up important notebooks and documents before experimenting with compatibility changes.

## Data locations

Default locations use the current user's XDG local data directory, normally:

| Location | Contents |
| --- | --- |
| `~/.local/share/office363/proton_prefix/` | Proton compatibility directory |
| `~/.local/share/office363/proton_prefix/pfx/` | Wine prefix, Office installation and account state |
| `~/.local/share/office363/runner/` | Managed umu-launcher and GE-Proton downloads |
| `~/.local/share/office363/install.log` | Persistent installation log |
| `~/.local/share/applications/office363-*.desktop` | Application launchers |

Prefixes and diagnostic traces may contain account information or document data. Keep them out of Git and redact logs before sharing them.

## Hyprland and other tiling compositors

Office runs through XWayland. The generated launchers give every app its own window class, `steam_app_office363_<app>` (`word`, `excel`, `powerpoint`, `outlook`, `onenote`), also set as `StartupWMClass`. Before, every window was `steam_app_default`, which many Hyprland configurations (caelestia, for example) tag as a game: idle inhibit while Office is open, tearing, forced fullscreen or a separate gaming workspace.

Office draws its drop shadow as separate thin, untitled XWayland windows. Rules that keep them from taking focus and keep documents opaque (Hyprland Lua config):

```lua
local office = "steam_app_office363_.*"
hl.window_rule({ match = { class = office, title = "^$", float = true },
                 no_focus = true, no_shadow = true, no_blur = true, no_dim = true, rounding = 0, opaque = true })
hl.window_rule({ match = { class = office }, opaque = true })
```

On scaled monitors XWayland scales Office up and it looks blurry. For sharp text set `xwayland:force_zero_scaling = true` and give Office the matching DPI (96 × monitor scale, e.g. 144 at 1.5) through `HKCU\Control Panel\Desktop\LogPixels`; Wine reads it when an app starts.

## Versioning and releases

`package.json` is the single version source. Use stable `MAJOR.MINOR.PATCH` versions (no `v` prefix or prerelease suffix). The GUI imports that version, Tauri reads it directly through `../package.json`, and the CLI reports it with `office363 --version`. Arch recipes, package filenames and GitHub release tags use the same value.

To change the version, run:

```bash
npm run version:set -- 0.2.0
npm run version:check
```

The first command updates `package.json` and the generated Cargo/npm manifest and lockfile copies together. Commit those files together. `npm run version:sync` regenerates the copies after a manual edit to `package.json`. CI rejects mismatches, and Cargo also checks its version against the central source during compilation. `npm version --no-git-tag-version` uses the same synchronization hook.

## Automated packages

[Linux package workflow](https://github.com/amarenyo/office363/actions/workflows/packages.yml)

Full x86-64 package builds run **only on manual dispatch or version tags**. Relevant branch pushes and pull requests run cached frontend/Rust source checks; documentation-only changes skip the workflow. Cargo/npm caches and short artifact retention reduce repeated runner time and storage.

After committing and publishing the version change, start a package build and release with:

```bash
gh workflow run packages.yml --repo amarenyo/office363 --ref main
```

The workflow creates `v<version>` on its exact tested commit and publishes a GitHub release **only after all package installation/startup checks pass**. An existing matching version tag can also trigger the workflow; CI rejects tags that disagree with `package.json`. Release publication uses `gh` with write access limited to the final job. Existing releases are never overwritten; bump the version before starting the next release. Conflicting tags and existing releases are detected before the expensive build starts.

Package artifacts:

| Artifact | Build and installation checks |
| --- | --- |
| AppImage | Built on Ubuntu 22.04, extracted without FUSE, CLI and visible GUI startup tested |
| DEB | Installed with APT on Ubuntu 22.04, metadata, CLI and visible GUI startup tested |
| RPM | Built on Ubuntu 22.04, installed with DNF in Fedora 45, CLI and visible GUI startup tested |
| `.pkg.tar.zst` | Repackaged with `makepkg` from the tested DEB executable, installed on Arch with `pacman`, CLI and visible GUI startup tested |

Download all four packages, the binary `PKGBUILD` and combined `SHA256SUMS` from [GitHub Releases](https://github.com/amarenyo/office363/releases). Release assets remain available after the temporary workflow artifacts expire (three days). The application is compiled once for all formats. The Arch package can be installed on Arch-based systems such as CachyOS:

```bash
sudo pacman -U ./office363-*.pkg.tar.zst
```

CachyOS uses the Arch package format; this workflow tests Arch Linux rather than a separate CachyOS installation. No AUR submission is performed. A separate source-build recipe is also available. To build the Arch package natively from a committed checkout, run `bash scripts/ci/prepare-arch.sh /tmp/office363-arch`, then run `makepkg -si` from that directory as a regular user with the listed build dependencies installed.

CI also checks that the executable does not directly require an OpenSSL ABI, and downloads the pinned OneNote dependencies over HTTPS into a temporary test prefix to verify certificate handling, hashes and safe replacement of runner symlinks.

CI checks package installation and installer startup. It does not install Microsoft 365, sign in to a Microsoft account or validate Office document editing and synchronization. GUI smoke tests use software rendering and disable the WebKit sandbox only inside the disposable CI environment. Passing these checks is not a promise of universal distribution or Office compatibility.

## Development

| Path | Purpose |
| --- | --- |
| `src/` | TypeScript installer interface |
| `src-tauri/src/` | Rust installer, CLI, runner and desktop integration |
| `src-tauri/resources/` | Embedded, project-built compatibility DLLs |
| `shims/ole32/` | COM/WinRT, rendering, HTTP and LDAP compatibility |
| `shims/inkobj/` | OneNote ink COM compatibility |
| `shims/sppc/` | Licensing API compatibility shim |
| `shims/tests/` | Targeted x64 Windows regression probes |
| [HANDOFF.md](HANDOFF.md) | Maintainer notes, validation scope and known pitfalls |

Rebuilding the shims requires an x64 MinGW compiler (`x86_64-w64-mingw32-gcc`). The existing Makefiles build the shim DLLs; the ink shim output must be copied into `src-tauri/resources/` after rebuilding it. Each regression probe documents its compilation command and required test environment in its source header.

Useful checks:

```bash
npm run build
cargo check --locked --manifest-path src-tauri/Cargo.toml
git diff --check
```

## License and acknowledgments

The project uses [LGPL-2.1](LICENSE). The `sppc` and `ole32` compatibility work is based in part on [Tombert/office365_flake](https://github.com/Tombert/office365_flake). See the shim sources and [shim license](shims/LICENSE.LGPL-2.1).

Office363 also relies on the work of Wine, GE-Proton, umu-launcher and Winetricks. Their components retain their own licenses. Microsoft 365, ODT, WebView2, fonts and Microsoft runtime downloads retain Microsoft's applicable license terms.
