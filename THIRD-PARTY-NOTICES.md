# Third-Party Notices / 第三方声明

FlexColor Reborn is an independent clean-room implementation released under the
[MIT License](LICENSE). It is **not affiliated with, endorsed by, or sponsored by
Hasselblad, Imacon, or their affiliates**. `FlexColor`, `Hasselblad`, `Imacon`,
and `Flextight` are trademarks of their respective owners and are used only to
describe compatibility.

## 1. Specification and public research references

No source code, binaries, firmware, ICC profiles, icons, bitmaps, installers, or
other copyrighted assets from the original FlexColor software are included in
this repository. Public references used to understand file formats and behavior:

- [narrowstacks/flexdrum](https://github.com/narrowstacks/flexdrum) — public
  reverse-engineering notes under `docs/re` (3F container, image pipeline,
  Flextight protocol, firmware headers, holder optical codes). Only ideas and
  format facts were used; no code was copied.
- Mo0OLi, 《很多朋友对去色罩还是很头疼》, Xiaohongshu, 2025-06-24 (updated
  2025-09-03) — problem background, workflow and practical constraints for
  Cineon-domain orange-mask removal.
- HaoskyHuang (黄昊 Haosky), 《浅谈柯达 Cineon》, Zhihu — public Cineon 10-bit
  log encoding and anchor theory (95 / 470 / 685).
- Wavechaser/NamiColor public README and source comments (GPL-3.0) — consulted
  only for public mathematical steps and boundary discussion. No GPL source,
  DCTL, or code was copied; `fcr/density.py` is an independent implementation of
  the published mathematics.
- The original FlexColor 4.8.9.1 installer was inspected read-only on a local
  machine solely to confirm package layout, file inventory, license text, and
  firmware metadata. None of its contents are redistributed here.

See [docs/CLEANROOM.md](docs/CLEANROOM.md) and
[docs/DENSITY_PRINCIPLES.md](docs/DENSITY_PRINCIPLES.md) for the full clean-room
statement and mathematical derivation.

## 2. Bundled or required open-source components

| Component | Role | License / notice |
| --- | --- | --- |
| Python 3.11+ | Runtime | PSF License 2.0 |
| NumPy (`numpy>=1.26`) | Numerical array operations | BSD-3-Clause |
| Pillow (`Pillow>=10.0`) | Image/ICC/JPEG/TIFF I/O | HPND (Historical Permission Notice and Disclaimer) |
| PyInstaller | Windows executable packaging (build tool; bootloader included in binaries) | GPL-2.0-or-later with bootloader exception |
| .NET Framework 4.x WinForms | Installer/uninstaller GUI (Windows system component, not bundled) | Microsoft Windows component terms |
| Microsoft Edge or Google Chrome | Optional app-mode window host for the local Web UI (not bundled) | Respective browser licenses |

The Windows release executables bundle a Python runtime built with PyInstaller;
their corresponding source is this repository. For dependency license texts,
refer to each project's distribution.

## 3. Bundled AI dust-removal components (offline installer payload)

The **AI Deep Dust Removal** feature ships all three open-source implementations
inside the Windows installer and portable archives and the macOS release `.app`
(`seed/components`; 269 files and about 210 MB extracted for Windows x64, with
platform-specific Node.js / CoreML runtime assets for macOS) so it works fully
offline and remains usable even if the upstream repository becomes unavailable. On first launch the application
copies the bundled component and its `pureneg-active-<platform>.json` pointer
into the writable user data `components/` directory. The component binaries are
not tracked in this source repository or its Git history; licence texts and
third-party notices are preserved in the bundled `components/` directory and in
this document.

The bundled baseline is the official component release
`Toshihiko-Lin/openrevelare-models` `pureneg-cbcc9fc825ba-v1` (PURE Neg revision
`cbcc9fc825ba9aaf12304c7e9524643995faf4dd`). Upstream auto-updates remain
enabled: the app checks for updates at startup (1.5 s delay), every 6 hours
while running, and on manual request. Each update requires the SHA-256 asset
digests published in the GitHub Releases API (a Gitee mirror may serve downloads,
but without matching GitHub digests the update is rejected), is extracted into
an isolated staging directory, passes adapter/model self-tests, and only then
atomically switches the active pointer. If anything fails, the currently
working (bundled or previously updated) component remains active. Build scripts
can re-create the offline bundle with `tools/prepare_ai_bundle.py`; building
an installer without the bundle requires `--no-bundle-ai` explicitly.

| Upstream component | Role | License / notice |
| --- | --- | --- |
| [film-dust](https://github.com/magholmes/film-dust) by Magnus Holmes | Dust/fibre detection and real pixel-artifact repair engine (embedded in PURE Neg) | MIT |
| [PURE Neg](https://github.com/easonzhangbin/PURENeg) (adapted in [Toshihiko-Lin/PURENeg](https://github.com/Toshihiko-Lin/PURENeg)) | Fibre tracking, scratch/soft-dust review, scene/structure protection, FibreNet model | MIT |
| [OpenRevelare Models](https://github.com/Toshihiko-Lin/openrevelare-models) `pureneg-<revision>-vN` releases (baseline `pureneg-cbcc9fc825ba-v1`) | Cross-platform runtime packages: `pureneg-model-host` (Windows/Linux x64, ONNX/DirectML or CPU) and `image-codec` (macOS arm64/x64, CoreML) | Model host: GPL-3.0 |
| Node.js `v24.14.1`, ONNX Runtime, .NET and other bundled dependencies | Execution runtime distributed inside the upstream component archives | Respective licenses and notices shipped in the archives |

The application talks to the component through process boundaries
(command-line/JSON over stdio) and does not copy the GPL-3.0 host code into
this repository. Deep-WB (not used by this feature) has a separate
CC BY-NC-SA 4.0 license and is not included.

## 4. Demo and visual assets

- `assets/demo_scene.jpg`, `examples/demo_848.fff`, the application icon
  (`assets/flexcolor_reborn.ico`, `assets/icon_256.png`, `fcr/web/favicon.ico`),
  and all UI icons are self-authored or generated by scripts in this repository.
- Screenshots under `assets/screenshots/` were captured from this project and
  were sanitized to remove local machine paths before publication.

## 5. Trademarks and no warranty

Nothing in this repository grants rights to Hasselblad/Imacon trademarks,
proprietary file samples, firmware, or original software resources. The software
is provided "AS IS", without warranty of any kind, as stated in the MIT License.
