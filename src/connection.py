"""Explicit direct or SOCKS5 routing. Never bypass a saved proxy on failure."""
from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import sys
import tarfile
import tempfile
import time
import uuid
import engine
import i18n

FILE = 'proxy.json'
PROFILES_FILE = 'proxy_profiles.json'
LABEL = 'Прокси SOCKS5'
MISSING = 'В настройках → Прокси выбери прямое подключение или SOCKS5.'
SWITCH = 'Для смены прокси или режима подключения полностью выйди из BYOND, включая значок в трее.'
INVALID = 'Укажи адрес и порт SOCKS5, например 127.0.0.1:1080.'
MAX_PROFILE_BYTES = 256 * 1024
SING_ARCHIVE = 'sing-box.tar.gz'
SING_SHA256 = '24cadd90f6907ea0c5786a7dd61a3bfc1aa6b6fd0c4455fcf8737b57f6018f33'


@dataclass(frozen=True)
class Direct:
    key = 'direct'


DIRECT = Direct()
SCOPES = ('launcher', 'game', 'byond')
SCOPE_KEYS = {'launcher': 'proxy_launcher', 'game': 'proxy_game', 'byond': 'proxy_byond'}
SCOPE_NAMES = {'launcher': 'лаунчер', 'game': 'игра', 'byond': 'BYOND'}


@dataclass(frozen=True)
class Endpoint:
    host: str
    port: int
    username: str = ''
    password: str = ''
    profile_id: str = ''

    @property
    def address(self):
        host = f'[{self.host}]' if ':' in self.host else self.host
        return f'{host}:{self.port}'

    @property
    def key(self):
        identity = self.address
        if self.username or self.password:
            identity += '\0' + self.username + '\0' + self.password
        return hashlib.sha256(identity.encode('utf-8')).hexdigest()

    @property
    def target(self):
        # Only a verified numeric peer may be passed to socat.
        ip = ipaddress.ip_address(self.host)
        if '%' in self.host or not 1 <= self.port <= 65535:
            raise RuntimeError(INVALID)
        return f'TCP{ip.version}:{self.address},nodelay,connect-timeout=8'


@dataclass(frozen=True)
class ProxyProfile:
    id: str
    name: str
    host: str
    port: int
    username: str = ''
    password: str = ''

    @property
    def address(self):
        host = f'[{self.host}]' if ':' in self.host else self.host
        return f'{host}:{self.port}'

    def endpoint(self):
        return Endpoint(self.host, self.port, self.username, self.password, self.id)


def _credential(value, label):
    if not isinstance(value, str):
        raise ValueError(f'{label}: недопустимое значение.')
    if len(value.encode('utf-8')) > 255:
        raise ValueError(f'{label} слишком длинный: до 255 байт.')
    return value


def _credentials(username, password):
    username = _credential(username, 'Логин')
    password = _credential(password, 'Пароль')
    if password and not username:
        raise ValueError('Для пароля укажи логин прокси.')
    return username, password


def parse(value):
    if not isinstance(value, str) or len(value) > 320:
        raise ValueError(INVALID)
    value = value.strip()
    if '@' in value:
        raise ValueError('Нужен SOCKS5 без логина и пароля.')
    m = re.fullmatch(r'(?:(?:socks5h?|socks)://)?(\[[0-9a-f:.]+\]|[a-z0-9._-]+):([0-9]{1,5})/?', value, re.I | re.ASCII)
    if not m or not 1 <= int(m[2]) <= 65535:
        raise ValueError(INVALID)
    host = m[1].lower()
    try:
        if host.startswith('['):
            host = str(ipaddress.IPv6Address(host[1:-1]))
        elif re.fullmatch('[0-9.]+', host):
            host = str(ipaddress.IPv4Address(host))
        elif len(host) > 253 or not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', part)
                                       for part in host.split('.')):
            raise ValueError
    except ValueError:
        raise ValueError(INVALID) from None
    if host in ('::', '0.0.0.0'):
        raise ValueError('Укажи адрес прокси вместо адреса для прослушивания.')
    return Endpoint(host, int(m[2]))


def profile_fields(host, port, username='', password=''):
    if not isinstance(host, str):
        raise ValueError(INVALID)
    host = host.strip()
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1]
    if isinstance(port, bool) or not isinstance(port, (str, int)):
        raise ValueError(INVALID)
    port_text = str(port).strip()
    if not re.fullmatch(r'[0-9]{1,5}', port_text):
        raise ValueError(INVALID)
    value = f'[{host}]:{int(port_text)}' if ':' in host else f'{host}:{int(port_text)}'
    endpoint = parse(value)
    username, password = _credentials(username, password)
    return endpoint.host, endpoint.port, username, password


def _read_json(path, limit):
    with path.open('rb') as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('Файл слишком большой')
    return json.loads(raw)


def _decode_previous(value):
    if isinstance(value, str):
        return parse(value)
    if isinstance(value, dict) and set(value) <= {'address', 'socks5', 'username', 'password', 'profile'}:
        raw = value.get('address', value.get('socks5'))
        endpoint = parse(raw)
        username, password = _credentials(value.get('username', ''), value.get('password', ''))
        profile_id = value.get('profile', '')
        if not isinstance(profile_id, str) or len(profile_id) > 64:
            raise ValueError(INVALID)
        return Endpoint(endpoint.host, endpoint.port, username, password, profile_id)
    raise ValueError(INVALID)


def _encode_previous(endpoint):
    if not endpoint.username and not endpoint.password and not endpoint.profile_id:
        return endpoint.address
    doc = {'address': endpoint.address}
    if endpoint.username:
        doc['username'] = endpoint.username
    if endpoint.password:
        doc['password'] = endpoint.password
    if endpoint.profile_id:
        doc['profile'] = endpoint.profile_id
    return doc


def _settings():
    try:
        path = engine.DATA / FILE
        if path.stat().st_size > 4096:
            raise ValueError
        doc = json.loads(path.read_bytes())
        if not isinstance(doc, dict):
            raise ValueError
        if doc.get('mode') == 'direct' and set(doc) <= {'mode', 'previous'}:
            previous = None
            if 'previous' in doc:
                try:
                    previous = _decode_previous(doc['previous'])
                except (ValueError, TypeError, KeyError):
                    previous = None
            return DIRECT, previous
        if not set(doc) <= {'socks5', 'username', 'password', 'profile'} or 'socks5' not in doc:
            raise ValueError
        endpoint = parse(doc['socks5'])
        username, password = _credentials(doc.get('username', ''), doc.get('password', ''))
        profile_id = doc.get('profile', '')
        if not isinstance(profile_id, str) or len(profile_id) > 64:
            raise ValueError
        chosen = Endpoint(endpoint.host, endpoint.port, username, password, profile_id)
        return chosen, chosen
    except FileNotFoundError:
        raise RuntimeError(MISSING) from None
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        raise RuntimeError('Проверь сохранённый адрес в настройках → Прокси.') from None


def selected():
    return _settings()[0]


def direct():
    try:
        return selected() == DIRECT
    except RuntimeError:
        return False


def scope_enabled(scope, conf=None):
    if scope not in SCOPE_KEYS:
        raise ValueError('Неизвестный маршрут прокси.')
    conf = engine.load() if conf is None else conf
    if conf.get('proxy_bypass_regions'):
        return True
    return bool(conf.get(SCOPE_KEYS[scope], True))


def route(scope):
    if scope not in SCOPE_KEYS:
        raise ValueError('Неизвестный маршрут прокси.')
    if not scope_enabled(scope):
        return DIRECT
    return selected()


def direct_route(scope):
    try:
        return route(scope) == DIRECT
    except RuntimeError:
        return False


def checked_route(scope):
    endpoint = route(scope)
    if endpoint == DIRECT:
        return DIRECT
    return probe(endpoint)


def active_scopes(conf=None):
    conf = engine.load() if conf is None else conf
    if conf.get('proxy_bypass_regions'):
        return ['все маршруты (обход регионов)']
    return [SCOPE_NAMES[scope] for scope in SCOPES if scope_enabled(scope, conf)]


def tunnel_config(endpoint, debug=False):
    config = json.loads((engine.BASE / 'online/tunnel.json').read_bytes())
    outbound = config['outbounds'][0]
    if endpoint.username:
        outbound['username'] = endpoint.username
    if endpoint.password:
        outbound['password'] = endpoint.password
    if debug:
        config['log'] = {'level': 'debug', 'disabled': False}
    return config


def load():
    endpoint = selected()
    if endpoint == DIRECT:
        raise RuntimeError('Для этого режима нужен SOCKS5.')
    return endpoint


def previous():
    try:
        return _settings()[1]
    except RuntimeError:
        return None


def save_direct():
    try:
        last = selected()
    except RuntimeError:
        last = None
    if last == DIRECT:
        last = previous()
    doc = {'mode': 'direct'}
    if last and last != DIRECT:
        doc['previous'] = _encode_previous(last)
    engine.atomic(engine.DATA / FILE, (json.dumps(doc, ensure_ascii=False) + '\n').encode('utf-8'))


def netns(pid='self'):
    return os.readlink(f'/proc/{pid}/ns/net')


def direct_child():
    # The launcher pins both the selected route and its original net namespace.
    # An inherited variable by itself cannot opt a tunnel session into direct mode.
    if os.environ.get('BYONIX_EXPECTED_SOCKS') != DIRECT.key:
        return False
    if (route('game') != DIRECT or os.environ.get('BYONIX_DIRECT_NETNS') != netns()
            or 'BYONIX_RELAY_PORT' in os.environ):
        raise RuntimeError('Режим сети изменился. Перезапусти BYOND.')
    return True


def save(value, username='', password='', profile_id=''):
    endpoint = parse(value)
    username, password = _credentials(username, password)
    if not isinstance(profile_id, str) or len(profile_id) > 64:
        raise ValueError(INVALID)
    doc = {'socks5': endpoint.address}
    if username:
        doc['username'] = username
    if password:
        doc['password'] = password
    if profile_id:
        doc['profile'] = profile_id
    engine.atomic(engine.DATA / FILE, (json.dumps(doc, ensure_ascii=False) + '\n').encode('utf-8'))
    return Endpoint(endpoint.host, endpoint.port, username, password, profile_id)


def _read_profiles_doc():
    try:
        doc = _read_json(engine.DATA / PROFILES_FILE, MAX_PROFILE_BYTES)
    except (OSError, ValueError, RecursionError):
        return [], ''
    if not isinstance(doc, dict) or not isinstance(doc.get('profiles', []), list):
        return [], ''
    profiles = []
    for item in doc.get('profiles', [])[:200]:
        try:
            profiles.append(_profile_from_doc(item))
        except (ValueError, TypeError):
            continue
    selected = doc.get('selected', '')
    if not isinstance(selected, str) or selected not in {profile.id for profile in profiles}:
        selected = ''
    return profiles, selected


def _write_profiles(profiles, selected=''):
    doc = {
        'selected': selected if selected in {profile.id for profile in profiles} else '',
        'profiles': [{
            'id': profile.id,
            'name': profile.name,
            'host': profile.host,
            'port': profile.port,
            'username': profile.username,
            'password': profile.password,
        } for profile in profiles],
    }
    engine.atomic(engine.DATA / PROFILES_FILE, (json.dumps(doc, ensure_ascii=False) + '\n').encode('utf-8'))


def _profile_from_doc(item):
    if not isinstance(item, dict):
        raise ValueError('Некорректный профиль')
    profile_id = item.get('id', '')
    if not isinstance(profile_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', profile_id):
        raise ValueError('Некорректный идентификатор профиля.')
    host, port, username, password = profile_fields(
        item.get('host'), item.get('port'), item.get('username', ''), item.get('password', ''))
    raw_name = item.get('name', '')
    name = ' '.join(raw_name.split())[:60] if isinstance(raw_name, str) else ''
    name = name or host
    return ProxyProfile(profile_id, name, host, port, username, password)


def profiles():
    return _read_profiles_doc()[0]


def find_profile(profile_id):
    for profile in profiles():
        if profile.id == profile_id:
            return profile
    return None


def active_profile_id():
    try:
        endpoint = selected()
    except RuntimeError:
        return ''
    return '' if endpoint == DIRECT else endpoint.profile_id


def upsert_profile(name, host, port, username='', password='', profile_id=''):
    host, port, username, password = profile_fields(host, port, username, password)
    existing, selected = _read_profiles_doc()
    index = None
    if profile_id:
        if not isinstance(profile_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', profile_id):
            raise ValueError('Профиль не найден.')
        index = next((i for i, profile in enumerate(existing) if profile.id == profile_id), None)
        if index is None:
            raise ValueError('Профиль не найден.')
    else:
        profile_id = uuid.uuid4().hex
    if not isinstance(name, str):
        name = ''
    name = ' '.join(name.split())[:60] or host
    taken = {profile.name.casefold() for profile in existing if profile.id != profile_id}
    base, counter = name, 2
    while name.casefold() in taken:
        suffix = f' {counter}'
        name = base[:60 - len(suffix)] + suffix
        counter += 1
    profile = ProxyProfile(profile_id, name, host, port, username, password)
    if index is None:
        existing.append(profile)
    else:
        existing[index] = profile
    _write_profiles(existing, selected)
    return profile


def delete_profile(profile_id):
    existing, selected = _read_profiles_doc()
    remaining = [profile for profile in existing if profile.id != profile_id]
    if len(remaining) == len(existing):
        raise ValueError('Профиль не найден.')
    if selected == profile_id:
        selected = ''
    _write_profiles(remaining, selected)
    return remaining


def activate_profile(profile_id):
    existing = profiles()
    profile = next((item for item in existing if item.id == profile_id), None)
    if profile is None:
        raise RuntimeError('Профиль прокси не найден.')
    endpoint = profile.endpoint()
    save(endpoint.address, endpoint.username, endpoint.password, endpoint.profile_id)
    _write_profiles(existing, profile_id)
    return endpoint


def _read_exact(stream, size):
    data = b''
    while len(data) < size:
        chunk = stream.recv(size - len(data))
        if not chunk:
            raise RuntimeError('Прокси закрыл соединение до подтверждения SOCKS5.')
        data += chunk
    return data


def _greeting(stream, endpoint):
    auth = bool(endpoint.username or endpoint.password)
    stream.sendall(b'\x05\x02\x00\x02' if auth else b'\x05\x01\x00')
    reply = _read_exact(stream, 2)
    if reply == b'\x05\xff':
        raise RuntimeError('Прокси не принимает выбранный способ авторизации.')
    if reply == b'\x05\x02':
        if not auth:
            raise RuntimeError('Прокси требует логин и пароль.')
        username = endpoint.username.encode('utf-8')
        password = endpoint.password.encode('utf-8')
        stream.sendall(b'\x05' + bytes([len(username)]) + username + bytes([len(password)]) + password)
        result = _read_exact(stream, 2)
        if len(result) != 2 or result[0] != 5 or result[1] != 0:
            raise RuntimeError('Прокси отклонил логин или пароль.')
    elif reply != b'\x05\x00':
        raise RuntimeError('Прокси не подтвердил SOCKS5. Проверь адрес и порт.')


def _socks_connect(stream, endpoint):
    _greeting(stream, endpoint)
    stream.sendall(b'\x05\x01\x00\x01' + socket.inet_aton('1.1.1.1') + struct.pack('!H', 443))
    head = _read_exact(stream, 4)
    if head[0] != 5 or head[2] != 0:
        raise RuntimeError('Прокси вернул некорректный ответ SOCKS5.')
    if head[1] != 0:
        raise RuntimeError('Прокси не пропускает трафик. Проверь соединение.')
    atyp = head[3]
    if atyp == 1:
        _read_exact(stream, 6)
    elif atyp == 4:
        _read_exact(stream, 18)
    elif atyp == 3:
        length = _read_exact(stream, 1)[0]
        _read_exact(stream, length + 2)
    else:
        raise RuntimeError('Прокси вернул некорректный ответ SOCKS5.')


def probe(endpoint):
    try:
        with socket.create_connection((endpoint.host, endpoint.port), timeout=4) as stream:
            stream.settimeout(4)
            _socks_connect(stream, endpoint)
            peer = str(ipaddress.ip_address(stream.getpeername()[0]))
            return Endpoint(peer, endpoint.port, endpoint.username, endpoint.password, endpoint.profile_id)
    except OSError:
        raise RuntimeError('Прокси недоступен. Проверь адрес и порт в настройках → Прокси.') from None


def checked():
    return probe(load())


def _measure_ms(action):
    samples = []
    last = None
    for _ in range(2):
        start = time.perf_counter()
        try:
            action()
        except (OSError, RuntimeError) as error:
            last = error
            continue
        samples.append((time.perf_counter() - start) * 1000.0)
    if not samples:
        raise last if last else RuntimeError('Прокси не ответил.')
    samples.sort()
    return round(samples[len(samples) // 2], 2)


def _tcp_connect(endpoint, timeout=2):
    with socket.create_connection((endpoint.host, endpoint.port), timeout=timeout):
        pass


def _tcp_rtt(endpoint, timeout=2):
    with socket.create_connection((endpoint.host, endpoint.port), timeout=timeout) as stream:
        stream.settimeout(timeout)
        _socks_connect(stream, endpoint)


def _udp_associate(endpoint, timeout=2):
    with socket.create_connection((endpoint.host, endpoint.port), timeout=timeout) as stream:
        stream.settimeout(timeout)
        _greeting(stream, endpoint)
        stream.sendall(b'\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00')
        head = _read_exact(stream, 3)
        if head[0] != 5 or head[1] != 0:
            raise RuntimeError('Прокси не разрешил UDP.')
        atyp = _read_exact(stream, 1)[0]
        if atyp == 1:
            _read_exact(stream, 4)
        elif atyp == 4:
            _read_exact(stream, 16)
        elif atyp == 3:
            _read_exact(stream, _read_exact(stream, 1)[0])
        else:
            raise RuntimeError('Прокси вернул неизвестный адрес UDP.')
        _read_exact(stream, 2)


def _friendly(error):
    if isinstance(error, OSError):
        return 'Прокси недоступен. Проверь адрес и порт.'
    return str(error)


def test_profile(profile):
    result = {'tcp_ms': None, 'connect_ms': None, 'udp_ok': False, 'udp_error': '', 'error': ''}
    endpoint = profile.endpoint() if isinstance(profile, ProxyProfile) else profile
    try:
        result['connect_ms'] = _measure_ms(lambda: _tcp_connect(endpoint))
        result['tcp_ms'] = _measure_ms(lambda: _tcp_rtt(endpoint))
    except (OSError, RuntimeError) as error:
        result['error'] = _friendly(error)
        return result
    try:
        _udp_associate(endpoint)
        result['udp_ok'] = True
    except (OSError, RuntimeError) as error:
        result['udp_error'] = _friendly(error)
    return result


def runtime():
    return engine.runtime_dir() / 'ss13-online'


def matches(path, endpoint):
    try:
        return path.read_text().strip() == endpoint.key
    except OSError:
        return False


def _digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def _unpack_sing_box(archive, target):
    archive = Path(archive)
    try:
        if not archive.is_file() or _digest(archive) != SING_SHA256:
            return False
    except OSError:
        return False
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with tarfile.open(archive, 'r:gz') as bundle:
            member = None
            for item in bundle:
                parts = item.name.split('/')
                if (item.isfile() and item.name and not item.name.startswith('/')
                        and '..' not in parts and len(parts) >= 2 and parts[-1] == 'sing-box'):
                    member = item
                    break
            if member is None:
                return False
            source = bundle.extractfile(member)
            if source is None:
                return False
            with source:
                fd, name = tempfile.mkstemp(dir=target.parent, prefix='.sing-box-')
                temporary = Path(name)
                with os.fdopen(fd, 'wb') as output:
                    shutil.copyfileobj(source, output)
        temporary.chmod(0o755)
        os.replace(temporary, target)
        temporary = None
        return True
    except (OSError, tarfile.TarError):
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def binary():
    for path in (engine.DATA / 'bin/sing-box', engine.BASE / 'bin/sing-box', shutil.which('sing-box')):
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return str(Path(path).resolve())
    target = engine.DATA / 'bin/sing-box'
    for archive in (engine.DATA / 'downloads' / SING_ARCHIVE,
                    engine.BASE / 'downloads' / SING_ARCHIVE,
                    engine.BASE.parent / 'downloads' / SING_ARCHIVE):
        if _unpack_sing_box(archive, target):
            return str(target.resolve())
    raise RuntimeError('sing-box не найден. Нужен файл bin/sing-box или архив sing-box.tar.gz в downloads.')


def router(port):
    if not 1 <= port <= 65535:
        raise ValueError('Недопустимый порт.')
    endpoint = checked()
    outbound = {'type': 'socks', 'tag': 'upstream', 'server': endpoint.host,
                'server_port': endpoint.port, 'version': '5'}
    if endpoint.username:
        outbound['username'] = endpoint.username
    if endpoint.password:
        outbound['password'] = endpoint.password
    return {
        'log': {'disabled': True},
        'inbounds': [{'type': 'socks', 'listen': '127.0.0.1', 'listen_port': port}],
        'outbounds': [outbound],
        'route': {'final': 'upstream'},
    }


def _profile_test_result(error):
    message = i18n.english(str(error))
    return {'tcp_ms': None, 'connect_ms': None, 'udp_ok': False, 'udp_error': '', 'error': message}


def _english_test_result(result):
    result = dict(result)
    for key in ('error', 'udp_error'):
        if result.get(key):
            result[key] = i18n.english(str(result[key]))
    return result


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['test']:
            checked()
        elif sys.argv[1:] == ['profile-test']:
            try:
                doc = json.loads(sys.stdin.read(65536))
                host, port, username, password = profile_fields(
                    doc.get('host'), doc.get('port'), doc.get('username', ''), doc.get('password', ''))
                profile = ProxyProfile('test', 'test', host, port, username, password)
                print(json.dumps(_english_test_result(test_profile(profile)), ensure_ascii=False))
            except (ValueError, RuntimeError, OSError, TypeError, AttributeError, RecursionError) as error:
                print(json.dumps(_profile_test_result(error), ensure_ascii=False))
        elif sys.argv[1:] == ['binary']:
            print(binary())
        elif len(sys.argv) == 3 and sys.argv[1] == 'router':
            print(json.dumps(router(int(sys.argv[2]))))
        else:
            raise SystemExit(2)
    except (RuntimeError, ValueError) as err:
        sys.exit(i18n.english(str(err)))
