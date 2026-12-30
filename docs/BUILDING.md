# Byonix

[Русский](#russian) | [English](#english)

<a id="russian"></a>
## Сборка

Для установки используй [сборку Linux x86_64](https://github.com/quvis34/byonix/releases). Для проверки исходников нужны Linux, Python 3.11.4+, PyQt6 и iproute2.

```bash
QT_QPA_PLATFORM=offscreen python3 -B -m unittest discover tests
```

### Компоненты

Патчи Wine, DXVK, карты и интерфейса для Space Station 13 остаются частью сборки; запуск других BYOND-игр поддерживается поверх основной поддержки SS13.

- [Wine 11.23](../runtime/build-wine.sh) и вспомогательные Windows-бинарники собираются командой `bash runtime/build-wine.sh`. При упаковке с `--wine vendor/wine` в архив исходников добавляются архив Wine, подпись и ключ; исходники Wine также доступны на <https://www.winehq.org/>. Нужны зависимости сборки Wine, MinGW для i686, GNU Make, GnuPG и patch. Скрипт пересобирает изменённые модули для базового образа Wine.
- [Патченая сборка DXVK/Vulkan](../runtime/build-dxvk.sh) собирается командой `bash runtime/build-dxvk.sh /путь/к/dxvk build/vulkan` из DXVK 3.1.1 с подмодулями. Нужны meson, ninja, glslangValidator, Python Mako и i686-w64-mingw32-g++; выходной каталог должен быть новым.
- [Нативные панели Chromium](../src/native/build.sh) собираются командой `bash src/native/build.sh /путь/к/WebView2.nupkg`. Нужны заголовки Qt6 WebEngine Widgets и XCB, pkg-config, g++, MinGW, unzip и WebView2 SDK с хешем, указанным в скрипте.

### Упаковка

Для повторной упаковки распакуй архивы Linux и исходников в разные папки. Из архива Linux скопируй `runtime/payload` в каталог полного дерева исходников. При замене бинарных файлов проверь хеши в [native_session.py](../src/native_session.py), [byonix24.py](../src/byonix24.py), [engine.py](../src/engine.py) и `runtime/payload/SHA256SUMS`.

```bash
mkdir -p release
python3 -B runtime/package.py --out release --wine vendor/wine > release/SHA256SUMS
(cd release && sha256sum -c SHA256SUMS)
```

Для автономной проверки запусти `bash tests/offline.sh /путь/к/установщикам` в распакованном архиве Linux. Нужны Xvfb, xvfb-run, xauth, desktop-file-validate и [установочные файлы с указанными SHA-256](../runtime/setup_byonix.py).

### AppImage

AppImage собирается из дерева исходников командой `bash runtime/build_appimage.sh`. Скрипт копирует Python, PyQt6, Qt6 WebEngine, плагины, QML-модули, ресурсы и транзитивные зависимости в `AppDir`, затем запускает `appimagetool` (скачивается в кэш XDG, по умолчанию `~/.cache/byonix`, если его нет в `PATH` или `APPIMAGE_TOOL`). Готовый файл и `.sha256` появляются в `dist/`. Для сборки без упаковки: `bash runtime/build_appimage.sh --appdir build/AppDir --no-image`.

Для совместимости собирай AppImage в Ubuntu 24.04: проверенная сборка использует Python 3.12.3, PyQt6 6.12.1, Qt 6.12.1 и требует glibc 2.38+. Нужны Python 3, PyQt6 с QtNetwork/QtWidgets, Qt6 WebEngine с заголовками, `pkg-config`, `g++`, `curl` или `wget`. Если нативная панель собрана под другую версию Qt, пересобери `src/native/chromium.cpp` в этом окружении и обнови хеш `native/ByonixChromium` в `src/native_session.py` и `runtime/payload/SHA256SUMS` перед сборкой AppImage. Проверка без графического окружения:

```bash
XDG_DATA_HOME=/tmp/byonix-test HOME=/tmp/byonix-test ./dist/Byonix-*-x86_64.AppImage --self-check
```

---

<a id="english"></a>
## Building

To install, use the [Linux x86_64 build](https://github.com/quvis34/byonix/releases). Checking the source requires Linux, Python 3.11.4+, PyQt6 and iproute2.

```bash
QT_QPA_PLATFORM=offscreen python3 -B -m unittest discover tests
```

### Components

Wine, DXVK, map and interface patches for Space Station 13 remain part of the build; other BYOND games are supported on top of the main SS13 support.

- [Wine 11.23](../runtime/build-wine.sh) and Windows helper binaries are built with `bash runtime/build-wine.sh`. When packaging with `--wine vendor/wine`, the Wine archive, signature and key are added to the source archive; upstream Wine sources are also published at <https://www.winehq.org/>. Requires Wine build dependencies, i686 MinGW, GNU Make, GnuPG and patch. The script rebuilds the modified modules for the base Wine image.
- [Patched DXVK/Vulkan build](../runtime/build-dxvk.sh) is built with `bash runtime/build-dxvk.sh /path/to/dxvk build/vulkan` from DXVK 3.1.1 with submodules. Requires meson, ninja, glslangValidator, Python Mako and i686-w64-mingw32-g++; the output directory must be new.
- [Native Chromium panels](../src/native/build.sh) are built with `bash src/native/build.sh /path/to/WebView2.nupkg`. Requires Qt6 WebEngine Widgets and XCB headers, pkg-config, g++, MinGW, unzip and a WebView2 SDK matching the hash in the script.

### Packaging

To repackage, extract the Linux and source archives into separate folders. Copy `runtime/payload` from the Linux archive into the full source tree. When replacing binaries, check the hashes in [native_session.py](../src/native_session.py), [byonix24.py](../src/byonix24.py), [engine.py](../src/engine.py) and `runtime/payload/SHA256SUMS`.

```bash
mkdir -p release
python3 -B runtime/package.py --out release --wine vendor/wine > release/SHA256SUMS
(cd release && sha256sum -c SHA256SUMS)
```

For an offline check, run `bash tests/offline.sh /path/to/installers` in the extracted Linux archive. Requires Xvfb, xvfb-run, xauth, desktop-file-validate and [installers with the expected SHA-256 hashes](../runtime/setup_byonix.py).

### AppImage

The AppImage is built from the source tree with `bash runtime/build_appimage.sh`. The script copies Python, PyQt6, Qt6 WebEngine, plugins, QML modules, resources and transitive dependencies into `AppDir`, then runs `appimagetool` (downloaded to the XDG cache, `~/.cache/byonix` by default, if not found in `PATH` or `APPIMAGE_TOOL`). The finished file and `.sha256` appear in `dist/`. To build without packaging: `bash runtime/build_appimage.sh --appdir build/AppDir --no-image`.

For compatibility, build the AppImage on Ubuntu 24.04: the verified build uses Python 3.12.3, PyQt6 6.12.1, Qt 6.12.1 and requires glibc 2.38+. Requires Python 3, PyQt6 with QtNetwork/QtWidgets, Qt6 WebEngine headers, `pkg-config`, `g++`, `curl` or `wget`. If the native panel was built against a different Qt version, rebuild `src/native/chromium.cpp` in this environment and update the `native/ByonixChromium` hash in `src/native_session.py` and `runtime/payload/SHA256SUMS` before building the AppImage. Check without a graphical environment:

```bash
XDG_DATA_HOME=/tmp/byonix-test HOME=/tmp/byonix-test ./dist/Byonix-*-x86_64.AppImage --self-check
```
