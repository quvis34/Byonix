<p align="left">
  <a href="https://github.com/quvis34/byonix/releases"><img src="https://img.shields.io/badge/version-0.3.3--beta-6E7781.svg?style=for-the-badge" alt="0.3.3-beta"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-007EC6.svg?style=for-the-badge&logo=opensourceinitiative&logoColor=white" alt="License"></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/Linux-x86__64-FE7D37.svg?style=for-the-badge&logo=linux&logoColor=black" alt="Linux x86_64"></a>
  <a href="#requirements"><img src="https://img.shields.io/badge/glibc-2.38%2B-97CA00.svg?style=for-the-badge&logo=gnu&logoColor=white" alt="glibc 2.38+"></a>
  <a href="#about"><img src="https://img.shields.io/badge/Wine-11.23-E05D44.svg?style=for-the-badge&logo=wine&logoColor=white" alt="Wine 11.23"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/Python-PyQt6-3776AB.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python PyQt6"></a>
</p>

<br />

<div align="center">
  <h1 align="center">Byonix</h1>

  <p align="center">
    BYOND (and Space Station 13) launcher for GNU/Linux
    <br />
    <a href="#russian">Русский</a> |
    <a href="#english">English</a>
  </p>
</div>

<details>
<summary>Contents</summary>

- [Русский](#russian)
  - [О проекте](#о-проекте)
  - [Требования](#требования)
  - [Установка](#установка)
  - [Использование](#использование)
  - [Лицензия](#лицензия)
- [English](#english)
  - [About](#about)
  - [Requirements](#requirements)
  - [Installation](#installation)
  - [Usage](#usage)
  - [License](#license)

</details>

<details>
<summary>Screenshots</summary>

<table align="center">
  <tr>
    <td align="center"><a href="assets/screenshots/Screenshot_20261230_014135-1.png"><img src="assets/screenshots/Screenshot_20261230_014135-1.png" alt="Home" width="400"></a></td>
    <td align="center"><a href="assets/screenshots/Screenshot_20261230_013753-2.png"><img src="assets/screenshots/Screenshot_20261230_013753-2.png" alt="Servers" width="400"></a></td>
  </tr>
  <tr>
    <td align="center"><a href="assets/screenshots/Screenshot_20261230_014226-3.png"><img src="assets/screenshots/Screenshot_20261230_014226-3.png" alt="Server details" width="400"></a></td>
    <td align="center"><a href="assets/screenshots/Screenshot_20261230_013814-4.png"><img src="assets/screenshots/Screenshot_20261230_013814-4.png" alt="Settings" width="400"></a></td>
  </tr>
  <tr>
    <td align="center"><a href="assets/screenshots/Screenshot_20261230_021730-5.png"><img src="assets/screenshots/Screenshot_20261230_021730-5.png" alt="BYOND games" width="400"></a></td>
    <td align="center"><a href="assets/screenshots/Screenshot_20261230_021851-6.png"><img src="assets/screenshots/Screenshot_20261230_021851-6.png" alt="BYOND home" width="400"></a></td>
  </tr>
</table>

</details>

<a id="russian"></a>
## Русский

### О проекте

Byonix - лаунчер BYOND для GNU/Linux с огромным количеством ~~костылей~~ фиксов для нормальной работы на Linux.
Почти полностью автоматизированная подготовка окружения. Устанавливает зависимости, настраивает окружение, фиксит Wine, DXVK, ввод, рендеринг, нативные панели и др.
Умеет запускать BYOND как сервис через systemd, runit или OpenRC.
Имеется каталог серверов с поиском, пингом, избранным, списками игроков и прочим. Поддерживает учётные записи BYOND и прокси, может запускать игру через Chromium и WebView2… и многое другое.

### Требования

- Linux x86_64, glibc 2.38+, X11/XWayland, user namespaces
- Python 3.11+ с PyQt6 (QtWidgets, QtNetwork, QtWebEngine)
- `bash`, `curl`, `7z`, `cabextract`, `ldd`, `mount`, `setpriv`, `unshare`, `iproute2`
- Firefox или Python-модуль `curl_cffi` - для резервной загрузки, если `curl` блокируется сетью
- SOCKS5: `socat`, `/dev/net/tun`, `sing-box`; опционально: `wmctrl`, `xrandr`, `xdotool`, `zenity`, `notify-send`

### Установка

Скачай сборку со [страницы релизов](https://github.com/quvis34/byonix/releases).

#### Установка из архива

```bash
tar -xzf Byonix-*.tar.gz
cd Byonix-*
./install.sh
```

Для офлайн-установки положи нужные установщики (и `sing-box.tar.gz`) в одну папку и запусти `./install.sh --offline --sources /путь/к/установщикам`.

#### AppImage (экспериментально)

```bash
chmod +x Byonix-*.AppImage
./Byonix-*.AppImage
```

### Использование

1. Запустить Byonix
2. Дождаться автоматической установки недостающих компонентов
3. Войти в учётную запись BYOND (необязательно)
4. Наслаждаться

При первом запуске Byonix сам проверяет и устанавливает недостающие компоненты. Если загрузка не удалась, можно вручную положить нужный файл в папку загрузок лаунчера и повторить попытку.

Примечание: настройки, профили и установленные файлы игры сохраняются между обновлениями.

### Лицензия

Byonix является хард-форком [Pivo 2.6](https://github.com/sanek31/Pivo) и распространяется под GNU Affero General Public License v3.0 или новее. См. [LICENSE](LICENSE) и [licenses/NOTICE.md](licenses/NOTICE.md). С BYOND и Space Station 13 не связан.

---

<a id="english"></a>
## English

### About

Byonix is a BYOND launcher for GNU/Linux with a huge number of ~~workarounds~~ fixes to make it work properly on Linux.
Almost fully automated environment setup. Installs dependencies, configures the environment, fixes Wine, DXVK, input, rendering, native panels and more.
Can run BYOND as a service via systemd, runit or OpenRC.
Includes a server catalog with search, ping, favorites, player lists and more. Supports BYOND accounts and proxies, can launch the game through Chromium and WebView2… and much more.

### Requirements

- Linux x86_64, glibc 2.38+, X11/XWayland, user namespaces
- Python 3.11+ with PyQt6 (QtWidgets, QtNetwork, QtWebEngine)
- `bash`, `curl`, `7z`, `cabextract`, `ldd`, `mount`, `setpriv`, `unshare`, `iproute2`
- Firefox or the Python `curl_cffi` module - for fallback downloads when `curl` is throttled by the network
- SOCKS5: `socat`, `/dev/net/tun`, `sing-box`; optional: `wmctrl`, `xrandr`, `xdotool`, `zenity`, `notify-send`

### Installation

Download a build from the [releases page](https://github.com/quvis34/byonix/releases).

#### Archive installation

```bash
tar -xzf Byonix-*.tar.gz
cd Byonix-*
./install.sh
```

For an offline installation, put the required installers (and `sing-box.tar.gz`) into one folder and run `./install.sh --offline --sources /path/to/installers`.

#### AppImage (experimental)

```bash
chmod +x Byonix-*.AppImage
./Byonix-*.AppImage
```

### Usage

1. Launch Byonix
2. Wait for missing components to install automatically
3. Sign in to your BYOND account (optional)
4. Enjoy

On first launch, Byonix checks and installs missing components automatically. If a download fails, you can place the required file into the launcher's downloads folder manually and retry.

Note: settings, profiles and installed game files are preserved between updates.

### License

Byonix is a hard fork of [Pivo 2.6](https://github.com/sanek31/Pivo) and is distributed under the GNU Affero General Public License v3.0 or later. See [LICENSE](LICENSE) and [licenses/NOTICE.md](licenses/NOTICE.md). Not affiliated with BYOND or Space Station 13.

<p align="right"><a href="#russian">↑ Русский</a></p>
