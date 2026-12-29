"""HTTP-Abrufe der Crawler nur zu öffentlichen Adressen.

Die Crawler folgen Links auf fremden Webseiten. Damit eine präparierte Seite sie nicht auf Dienste im
eigenen Netz lenken kann (z. B. Router, NAS, Garage, OpenBao auf dem Rechner, der den Crawl startet),
prüft get() vor jedem Abruf und vor jeder Weiterleitung, dass der Host ausschließlich auf öffentliche
IP-Adressen auflöst. Weiterleitungen folgt get() selbst, Hop für Hop, statt sie requests zu überlassen.

Grenze: Zwischen Prüfung und Verbindung löst requests den Namen erneut auf. Ein DNS-Server, der in
dieser Zeit die Antwort wechselt (DNS-Rebinding), wird damit nicht ausgeschlossen. Ist ein Proxy
konfiguriert (HTTPS_PROXY), löst der Proxy den Namen selbst auf; seine Sicht auf das Netz prüft get() nicht.
"""
import ipaddress
import socket
import urllib.parse as up


MAX_WEITERLEITUNGEN = 10


class ZuVieleWeiterleitungen(ValueError):
    """Mehr als MAX_WEITERLEITUNGEN Weiterleitungen."""


class UnsichereAdresse(ValueError):
    """URL zeigt auf eine nicht öffentliche Adresse oder nutzt ein anderes Schema als http(s)."""


def adressen(host, port):
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise UnsichereAdresse(f"{host}: nicht auflösbar ({e})") from e
    return {ipaddress.ip_address(i[4][0].split("%", 1)[0]) for i in infos}


def oeffentlich(ip):
    """True nur für global routbare Adressen (keine privaten, Loopback-, Link-Local-, CGNAT-, Multicast-Netze)."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def pruefe_url(url):
    """Wirft UnsichereAdresse, wenn url nicht http(s) ist oder der Host eine nicht öffentliche Adresse hat."""
    teile = up.urlsplit(url)
    if teile.scheme not in ("http", "https"):
        raise UnsichereAdresse(f"Schema {teile.scheme!r} nicht erlaubt: {url}")
    host = teile.hostname
    if not host:
        raise UnsichereAdresse(f"kein Host: {url}")
    try:
        port = teile.port or (443 if teile.scheme == "https" else 80)
    except ValueError as e:
        raise UnsichereAdresse(f"ungültiger Port: {url}") from e
    try:
        ips = {ipaddress.ip_address(host)}
    except ValueError:
        ips = adressen(host, port)
    intern = sorted(str(ip) for ip in ips if not oeffentlich(ip))
    if intern or not ips:
        raise UnsichereAdresse(f"{host} zeigt auf nicht öffentliche Adresse {', '.join(intern)}")


def get(url, session=None, max_bytes=None, **kwargs):
    """requests.get mit Adressprüfung je Hop und optionalem Größenlimit; der Inhalt ist danach geladen (r.content).

    Wirft UnsichereAdresse, ZuVieleWeiterleitungen, requests.RequestException oder ValueError
    (Größenlimit überschritten).
    """
    kwargs.pop("allow_redirects", None)
    kwargs.pop("stream", None)
    eigene = session is None
    if eigene:
        import requests  # erst hier, damit Tests ohne requests auskommen

        session = requests.Session()  # eine Sitzung über alle Hops, damit Cookies erhalten bleiben
    try:
        for _ in range(MAX_WEITERLEITUNGEN + 1):
            pruefe_url(url)
            r = session.get(url, allow_redirects=False, stream=True, **kwargs)
            if r.is_redirect and r.headers.get("location"):
                neu = up.urljoin(r.url, r.headers["location"])
                r.close()
                if up.urlsplit(neu).netloc != up.urlsplit(url).netloc:
                    kwargs = ohne_anmeldedaten(kwargs)
                url = neu
                continue
            laden(r, max_bytes)
            return r
        raise ZuVieleWeiterleitungen(f"mehr als {MAX_WEITERLEITUNGEN} Weiterleitungen")
    finally:
        if eigene:
            session.close()


def ohne_anmeldedaten(kwargs):
    """Anmeldedaten nicht an einen anderen Host weitergeben (wie requests bei eigenen Weiterleitungen)."""
    kwargs = {k: v for k, v in kwargs.items() if k != "auth"}
    if kwargs.get("headers"):
        kwargs["headers"] = {k: v for k, v in kwargs["headers"].items()
                             if k.lower() not in ("authorization", "proxy-authorization", "cookie")}
    return kwargs


def laden(r, max_bytes):
    if max_bytes and int(r.headers.get("content-length") or 0) > max_bytes:
        r.close()
        raise ValueError(f"größer als {max_bytes} Bytes")
    teile, n = [], 0
    for chunk in r.iter_content(65536):
        n += len(chunk)
        if max_bytes and n > max_bytes:
            r.close()
            raise ValueError(f"größer als {max_bytes} Bytes")
        teile.append(chunk)
    r._content = b"".join(teile)  # noqa: SLF001 – macht r.content/r.text wie bei einem normalen get nutzbar
    r._content_consumed = True  # noqa: SLF001
