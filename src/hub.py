"""Linux-side server listing. Space Station 13 is the default catalog; other BYOND games can set their own."""
import ipaddress
import json
import os
import socket
import struct
import subprocess as sp
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, urlsplit
import engine as e
import i18n
import network, connection, byonix_log

DEFAULT_ENDPOINT = 'https://hub.cm-ss13.com/servers'
ENDPOINT_ENV = 'BYONIX_CATALOG_URL'
LIMIT = 8 * 1024 * 1024
STALE_AFTER = 15 * 60
MAX_ENDPOINTS = 8


def normalize_endpoint(value):
    if not isinstance(value, str):
        raise ValueError('Адрес каталога должен быть строкой.')
    value = value.strip()
    if not value or len(value) > 2048 or any(ch in value for ch in '\x00\r\n\t '):
        raise ValueError('Укажи HTTPS-адрес каталога.')
    parsed = urlsplit(value)
    if (parsed.scheme.lower() != 'https' or not parsed.hostname or parsed.username
            or parsed.password or parsed.fragment):
        raise ValueError('Каталог должен использовать HTTPS без логина и фрагмента.')
    return value


def parse_endpoints(text):
    values = []
    for part in str(text or '').replace(',', ' ').split():
        value = normalize_endpoint(part)
        if value not in values:
            values.append(value)
    if len(values) > MAX_ENDPOINTS:
        raise ValueError(f'Можно указать не более {MAX_ENDPOINTS} каталогов.')
    return values


def catalog_urls(layout=None):
    env = os.environ.get(ENDPOINT_ENV, '').strip()
    if env:
        configured = parse_endpoints(env)
        return configured or [DEFAULT_ENDPOINT]
    layout = e.LAYOUT if layout is None else layout
    if not isinstance(layout, dict):
        return [DEFAULT_ENDPOINT]
    raw = layout.get('catalog_urls')
    values = []
    if isinstance(raw, list):
        values.extend(normalize_endpoint(value) for value in raw)
    elif raw not in (None, ''):
        values.extend(parse_endpoints(raw))
    single = layout.get('catalog_url')
    if single not in (None, ''):
        values.extend(parse_endpoints(single))
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    if len(result) > MAX_ENDPOINTS:
        raise ValueError(f'Можно указать не более {MAX_ENDPOINTS} каталогов.')
    return result or [DEFAULT_ENDPOINT]


def configured_text(layout=None):
    layout = e.LAYOUT if layout is None else layout
    layout = layout if isinstance(layout, dict) else {}
    raw = layout.get('catalog_urls')
    values = raw if isinstance(raw, list) else []
    if layout.get('catalog_url'):
        values = [layout['catalog_url'], *values]
    return ', '.join(str(value) for value in values if value)


def save_catalog_urls(text):
    urls = parse_endpoints(text)
    layout = dict(e.layout())
    layout.pop('catalog_url', None)
    layout.pop('catalog_urls', None)
    if len(urls) == 1:
        layout['catalog_url'] = urls[0]
    elif urls:
        layout['catalog_urls'] = urls
    e.DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    e.atomic(e.DATA / 'layout.json', json.dumps(layout, ensure_ascii=False, indent=2).encode())
    e.LAYOUT = layout
    return urls


def clean(value, size):
    if not isinstance(value, str):
        return ''
    text = ''.join(c if c.isprintable() and unicodedata.category(c) != 'Cf'
                   else ' ' for c in value[:size * 3])
    return ' '.join(text.split())[:size]


def address(value):
    if not isinstance(value, str) or len(value) > 270:
        return ''
    try:
        return e.address(value)
    except ValueError:
        return ''


_IGNORED_KEYS = ('description', 'status', 'world_id', 'updated_at',
                 'admins', 'ai', 'enter', 'extreme_popcap', 'hard_popcap',
                 'host', 'popcap', 'respawn', 'revision', 'revision_date',
                 'soft_popcap', 'time_dilation_avg', 'vote',
                 'max_players', 'maxplayers', 'max_player_count', 'max_pop',
                 'max_population', 'maxpop', 'population_max', 'player_limit',
                 'player_cap', 'max_slots', 'slots')
PING_KEYS = ('ping', 'ping_ms', 'latency', 'latency_ms', 'rtt', 'rtt_ms')
FIELD_KEYS = {
    'map': ('map_name', 'map', 'mapname'),
    'players': ('players', 'player_count', 'population', 'pop'),
    'round_id': ('round_id', 'roundid', 'round'),
    'mode': ('mode', 'game_mode', 'gamemode'),
    'game_state': ('game_state', 'gamestate', 'round_state', 'state'),
    'version': ('version', 'byond_version', 'build'),
    'round_time': ('round_time', 'roundduration', 'round_duration', 'uptime'),
}
_HANDLED = {'address', 'online', 'name', 'topic_status', 'extra', *_IGNORED_KEYS}
for _keys in (PING_KEYS, *FIELD_KEYS.values()):
    _HANDLED.update(_keys)


def _integer(value, maximum=65535, positive=False):
    if type(value) is int:
        number = value
    elif isinstance(value, str) and value.strip().isdigit():
        number = int(value.strip())
    else:
        return None
    if not 0 <= number <= maximum or (positive and number <= 0):
        return None
    return number


def _latency(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not 0 <= number <= 60000:
        return None
    return round(number)


def _text(value, size=120):
    if isinstance(value, bool):
        return 'да' if value else 'нет'
    if isinstance(value, (int, float)):
        return str(round(value, 2) if isinstance(value, float) else value)
    if isinstance(value, (list, tuple)):
        parts = [clean(part, 60) if isinstance(part, str) else str(part)
                 for part in value[:12] if isinstance(part, (str, int, float)) and not isinstance(part, bool)]
        return clean(', '.join(part for part in parts if part), size)
    if isinstance(value, str):
        return clean(value, size)
    return ''


def _pick(sources, keys):
    for source in sources:
        for key in keys:
            if key in source:
                value = source[key]
                if value is not None:
                    return value
    return None


def _extras(item, topic):
    extra = {}
    saved = item.get('extra')
    if isinstance(saved, dict):
        for key, value in list(saved.items())[:16]:
            text = _text(value)
            if isinstance(key, str) and key and text:
                extra[clean(key, 32)] = text
    for source in (topic, item):
        for key, value in source.items():
            if (not isinstance(key, str) or key in _HANDLED or key.startswith('_')
                    or any(part in key.lower() for part in ('key', 'token', 'pass', 'secret', 'auth'))
                    or key in extra):
                continue
            text = _text(value)
            if text and len(extra) < 16:
                extra[key] = text
    return extra


def server_row(item, url):
    topic = item.get('topic_status')
    topic = topic if isinstance(topic, dict) else {}
    sources = (item, topic)
    players = _integer(_pick(sources, FIELD_KEYS['players']))
    name = clean(item.get('name'), 86) or url[8:]
    result = {
        'name': name,
        'map': clean(_pick(sources, FIELD_KEYS['map']), 44),
        'players': players,
    }
    ping = _latency(_pick(sources, PING_KEYS))
    if ping is not None:
        result['ping'] = ping
    for key in ('round_id', 'mode', 'game_state', 'version', 'round_time'):
        value = _pick(sources, FIELD_KEYS[key])
        if key == 'round_time' and type(value) in (int, float) and not isinstance(value, bool):
            if not 0 <= value <= 365 * 86400:
                continue
            value = round(value)
        text = _text(value, 80)
        if text:
            result[key] = text
    extra = _extras(item, topic)
    if extra:
        result['extra'] = extra
    return result


def _records(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ('servers', 'rows', 'data', 'results', 'items'):
            if key in data:
                found = _records(data[key])
                if isinstance(found, list):
                    return found
        mapped = []
        for url, item in data.items():
            if address(url) == url and isinstance(item, dict):
                mapped.append(dict(item, address=url))
        if mapped:
            return mapped
    raise ValueError('Каталог не содержит списка серверов')


def _server_address(item):
    for key in ('address', 'server_address', 'connect_url', 'uri', 'link'):
        url = address(item.get(key))
        if url:
            return url
    host = item.get('host') or item.get('ip')
    port = item.get('port')
    if isinstance(host, str) and str(port).isdigit():
        return address(f'{host}:{port}')
    return ''


def parse(data):
    records = _records(data)
    servers = {}
    for item in records:
        if not isinstance(item, dict) or item.get('offline') is True:
            continue
        if item.get('online') is not True and item.get('online') is not None:
            continue
        url = _server_address(item)
        if not url or url in servers:
            continue
        servers[url] = server_row(item, url)
        if len(servers) >= 3000:
            break
    if not servers:
        raise ValueError('Каталог не вернул доступных серверов')
    return servers


def save(name, value):
    e.atomic(e.DATA / name, json.dumps(value, ensure_ascii=False).encode())


def read(name):
    try:
        with (e.DATA / name).open('rb') as f:
            data = json.loads(f.read(LIMIT))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def favorites():
    return {url: clean(title, 86) or url[8:] for url, title in
            read('favorites.json').items() if url and address(url) == url}


def favorite_rows():
    stars = favorites()
    data = read('favorite_rows.json')
    result = {}
    for url, row in data.items():
        if url in stars and isinstance(row, dict):
            result[url] = dict(row)
    return result


def remember_favorite(url, row):
    if not url or address(url) != url or not isinstance(row, dict):
        return
    rows = read('favorite_rows.json')
    clean_row = {key: value for key, value in row.items()
                 if key in ('name', 'map', 'players', 'ping', 'round_id', 'mode',
                            'game_state', 'version', 'round_time', 'extra')
                 and isinstance(value, (str, int, float, dict)) and not isinstance(value, bool)}
    clean_row['name'] = clean(clean_row.get('name') or favorites().get(url, ''), 86) or url[8:]
    rows[url] = clean_row
    save('favorite_rows.json', rows)


def forget_favorite(url):
    rows = read('favorite_rows.json')
    if url in rows:
        rows.pop(url, None)
        save('favorite_rows.json', rows)


def cached():
    data = read('stations.json')
    try:
        stamp = time.strftime('%d.%m %H:%M', time.localtime(data['timestamp']))
        rows = data['rows']
        if not isinstance(rows, dict):
            return {}, ''
        catalog = [dict(r, address=url, online=True)
                   for url, r in rows.items() if isinstance(r, dict)]
        result = parse(catalog) if catalog else {}
        saved = favorite_rows()
        for url, name in favorites().items():
            result.setdefault(url, dict(saved.get(url, {'name': name})))
        pings = read('pings.json')
        if pings.get('timestamp') == data.get('timestamp') and isinstance(pings.get('rows'), dict):
            for url, value in pings['rows'].items():
                if url in result and type(value) is int and 0 <= value <= 60000:
                    result[url]['ping'] = value
        return result, stamp
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        return {}, ''


def cache_age():
    data = read('stations.json')
    stamp = data.get('timestamp')
    if type(stamp) is not int or stamp <= 0:
        return None
    return max(0, int(time.time()) - stamp)


def stale():
    age = cache_age()
    return age is None or age > STALE_AFTER


def _proxy_url(proxy):
    auth = ''
    if proxy.username:
        auth = quote(proxy.username, safe='') + ':' + quote(proxy.password, safe='') + '@'
    return f'socks5h://{auth}{proxy.address}'


def _host_port(url):
    value = url[8:] if url.startswith('byond://') else url
    host, sep, port = value.rpartition(':')
    if not sep or not port.isdigit() or not 0 < int(port) < 65536 or not host:
        raise ValueError('Некорректный адрес сервера')
    if host.startswith('[') and host.endswith(']'):
        host = host[1:-1]
    return host, int(port)


def _connect_request(host, port):
    address = b''
    try:
        parsed = ipaddress.ip_address(host)
        address = (b'\x01' + parsed.packed) if parsed.version == 4 else (b'\x04' + parsed.packed)
    except ValueError:
        raw = host.encode('idna')
        if not 0 < len(raw) < 256:
            raise ValueError('Некорректный адрес сервера')
        address = b'\x03' + bytes([len(raw)]) + raw
    return b'\x05\x01\x00' + address + port.to_bytes(2, 'big')


def _ping(host, port, proxy, timeout=1.6):
    start = time.perf_counter()
    if proxy is None:
        with socket.create_connection((host, port), timeout=timeout):
            pass
    else:
        with socket.create_connection((proxy.host, proxy.port), timeout=timeout) as stream:
            stream.settimeout(timeout)
            connection._greeting(stream, proxy)
            stream.sendall(_connect_request(host, port))
            head = connection._read_exact(stream, 4)
            if head[0] != 5 or head[1] != 0:
                raise OSError('SOCKS5 не подключился к серверу')
            size = {1: 6, 4: 18}.get(head[3])
            if size is not None:
                connection._read_exact(stream, size)
            elif head[3] == 3:
                connection._read_exact(stream, connection._read_exact(stream, 1)[0] + 2)
            else:
                raise OSError('SOCKS5 вернул неизвестный адрес')
    return max(0, round((time.perf_counter() - start) * 1000))


def _stream(host, port, proxy, timeout=2.5):
    if proxy is None:
        return socket.create_connection((host, port), timeout=timeout)
    stream = socket.create_connection((proxy.host, proxy.port), timeout=timeout)
    try:
        stream.settimeout(timeout)
        connection._greeting(stream, proxy)
        stream.sendall(_connect_request(host, port))
        head = connection._read_exact(stream, 4)
        if head[0] != 5 or head[1] != 0:
            raise OSError('SOCKS5 не подключился к серверу')
        size = {1: 6, 4: 18}.get(head[3])
        if size is not None:
            connection._read_exact(stream, size)
        elif head[3] == 3:
            connection._read_exact(stream, connection._read_exact(stream, 1)[0] + 2)
        else:
            raise OSError('SOCKS5 вернул неизвестный адрес')
        return stream
    except Exception:
        stream.close()
        raise


def _topic_request(host, port, proxy, query, timeout=3.0):
    data = query.encode('utf-8')
    if len(data) + 6 > 255:
        raise ValueError('Слишком длинный запрос BYOND.')
    packet = b'\x00\x83' + bytes([len(data) + 6]) + b'\x00' * 5 + data + b'\x00'
    with _stream(host, port, proxy, timeout) as stream:
        stream.sendall(packet)
        header = connection._read_exact(stream, 4)
        if header[:2] != b'\x00\x83':
            raise OSError('Сервер вернул некорректный ответ BYOND.')
        size = int.from_bytes(header[2:4], 'big')
        if size < 1 or size > 262144:
            raise OSError('Сервер вернул слишком большой ответ.')
        body = connection._read_exact(stream, size)
    kind, payload = body[0], body[1:]
    if kind == 0x00:
        return None
    if kind == 0x2A and len(payload) >= 4:
        return struct.unpack('<f', payload[:4])[0]
    if kind == 0x06:
        return payload.decode('utf-8', errors='replace')
    return payload.decode('utf-8', errors='replace')


def _player_names(data):
    if isinstance(data, list):
        names = []
        for item in data:
            if isinstance(item, str):
                name = clean(item, 80)
            elif isinstance(item, dict):
                name = clean(item.get('name') or item.get('ckey') or item.get('key') or '', 80)
            else:
                name = ''
            if name and name not in names:
                names.append(name)
        return names
    if isinstance(data, dict):
        for key in ('names', 'player_list', 'players_list', 'manifest', 'clients', 'crew'):
            if key in data:
                names = _player_names(data[key])
                if names:
                    return names
        players = data.get('players')
        if isinstance(players, (list, dict)):
            names = _player_names(players)
            if names:
                return names
        if isinstance(players, str) and not players.strip().isdigit():
            parts = [clean(part, 80) for part in players.replace(';', ',').split(',')]
            names = [part for part in parts if part]
            if names:
                return names
    return []


def _player_count(data, names):
    if isinstance(data, dict):
        for key in ('players', 'active_players', 'player_count', 'population', 'count'):
            value = data.get(key)
            number = _integer(value, maximum=100000)
            if number is not None:
                return number
    if isinstance(data, (int, float)) and not isinstance(data, bool):
        return max(0, int(data))
    return len(names) if names else None


def players(url):
    """Запросить у BYOND-сервера статус и, если сервер отдаёт, список игроков."""
    host, port = _host_port(url)
    proxy = None if connection.direct_route('launcher') else network.check_proxy('launcher')
    errors = []
    for query in ('?status&format=json', '?manifest&format=json'):
        try:
            payload = _topic_request(host, port, proxy, query)
        except (OSError, RuntimeError, ValueError, UnicodeError, struct.error) as err:
            errors.append(str(err))
            continue
        data = payload
        if isinstance(payload, str):
            text = payload.strip()
            if text:
                try:
                    data = json.loads(text)
                except ValueError:
                    try:
                        from urllib.parse import parse_qs
                        parsed = parse_qs(text, keep_blank_values=True)
                        data = {key: values[-1] for key, values in parsed.items()}
                    except ValueError:
                        data = text
        names = _player_names(data)
        count = _player_count(data, names)
        if names or count is not None:
            byonix_log.write('network', f'Players {url}: names {len(names)}, total {count}', 'debug')
            return {'names': names, 'count': count if count is not None else len(names),
                    'source': query}
    byonix_log.write('network', f'Failed to fetch players from {url}: {"; ".join(errors)}', 'warning')
    raise RuntimeError(errors[-1] if errors else 'Сервер не вернул список игроков.')


def ping_all():
    data = read('stations.json')
    rows, stamp = data.get('rows'), data.get('timestamp')
    if not isinstance(rows, dict) or type(stamp) is not int:
        raise RuntimeError('Список серверов ещё не загружен.')
    rows = dict(rows)
    saved = favorite_rows()
    for url, name in favorites().items():
        rows.setdefault(url, dict(saved.get(url, {'name': name})))
    if not rows:
        raise RuntimeError('Список серверов ещё не загружен.')
    targets = []
    for url in rows:
        try:
            host, port = _host_port(url)
        except ValueError:
            continue
        targets.append((url, host, port))
    if not targets:
        raise RuntimeError('В списке нет серверов для проверки.')
    proxy = None if connection.direct_route('launcher') else network.check_proxy('launcher')

    def measure(item):
        url, host, port = item
        try:
            return url, _ping(host, port, proxy)
        except (OSError, RuntimeError, ValueError, UnicodeError):
            return url, None

    results = {}
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = [pool.submit(measure, item) for item in targets]
        for future in as_completed(futures):
            url, value = future.result()
            if value is not None and value <= 60000:
                results[url] = value
    save('pings.json', {'timestamp': stamp, 'rows': results})
    byonix_log.write('network', f'TCP ping finished: {len(results)} of {len(targets)}', 'debug')
    return len(results)


def _has_ipv4(host):
    if not host:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    try:
        socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
        return True
    except OSError:
        return False


def _download_endpoint(endpoint, proxy):
    # Ignore .curlrc and NO_PROXY. Resolve the host on the SOCKS side.
    host = proxy.host if proxy else (urlsplit(endpoint).hostname or '')
    base = ['curl', '-q', '--silent', '--fail', '--proto', '=https']
    proxy_args = ['--proxy', _proxy_url(proxy) if proxy else '',
                  '--noproxy', '' if proxy else '*',
                  '--connect-timeout', '5', '--max-time', '15',
                  '--max-filesize', str(LIMIT), endpoint]
    # An unreachable IPv6 route can accept TLS yet never deliver HTTP.
    # Prefer IPv4 when it exists, and retry dual-stack only for resolution errors.
    prefer_v4 = _has_ipv4(host)
    args = base + (['-4'] if prefer_v4 else []) + proxy_args
    try:
        body = sp.run(args, check=True, capture_output=True, timeout=18,
                      env={'PATH': os.defpath}).stdout
    except sp.CalledProcessError as err:
        if not prefer_v4 or err.returncode not in (6, 7):
            raise
        body = sp.run(base + proxy_args, check=True, capture_output=True, timeout=18,
                      env={'PATH': os.defpath}).stdout
    if len(body) > LIMIT:
        raise ValueError('Каталог слишком большой')
    return parse(json.loads(body))


def update():
    endpoints = catalog_urls()
    direct = connection.direct_route('launcher')
    proxy=None if direct else network.check_proxy('launcher')
    rows = {}
    errors = []
    for endpoint in endpoints:
        try:
            rows.update(_download_endpoint(endpoint, proxy))
        except (OSError, sp.SubprocessError, ValueError, RecursionError) as err:
            errors.append(err)
    via_fallback = False
    if not rows and direct:
        previous = connection.previous()
        if previous is not None:
            try:
                fallback = connection.probe(previous)
            except (OSError, RuntimeError, ValueError):
                fallback = None
            if fallback is not None:
                for endpoint in endpoints:
                    try:
                        rows.update(_download_endpoint(endpoint, fallback))
                    except (OSError, sp.SubprocessError, ValueError, RecursionError) as err:
                        errors.append(err)
                if rows:
                    via_fallback = True
    if not rows:
        detail = errors[-1] if errors else 'нет доступных источников'
        if isinstance(detail, ValueError):
            raise detail
        if isinstance(detail, sp.CalledProcessError):
            raise RuntimeError(f'Каталог недоступен (код {detail.returncode}). Проверь подключение или прокси.')
        raise RuntimeError(f'Каталог недоступен: {detail}')
    previous, _ = cached()
    for url in favorites():
        if url in previous:
            remember_favorite(url, previous[url])
    save('stations.json', dict(timestamp=int(time.time()), rows=rows))
    byonix_log.write('network', f'Catalog updated: {len(rows)} servers'
                     + (' via saved proxy' if via_fallback else ''), 'info')
    return len(rows)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'players':
        try:
            print(json.dumps(players(sys.argv[2]), ensure_ascii=False))
        except (RuntimeError, OSError, ValueError, UnicodeError) as err:
            sys.exit(i18n.english(str(err)))
        sys.exit(0)
    if sys.argv[1:] == ['ping']:
        try:
            print(ping_all())
        except (RuntimeError, OSError, ValueError, UnicodeError) as err:
            sys.exit(i18n.english(str(err)))
        sys.exit(0)
    try:
        print(update())
    except RuntimeError as err:
        sys.exit(i18n.english(str(err)))
    except sp.CalledProcessError as err:
        sys.exit(f'Catalog unavailable (code {err.returncode}). Check the connection or proxy.')
    except (OSError, sp.SubprocessError, ValueError, RecursionError) as err:
        sys.exit('No update available. Check the connection or try again later.')
