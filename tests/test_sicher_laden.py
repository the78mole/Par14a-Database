"""Tests für sicher_laden: Crawler-Abrufe nur zu öffentlichen Adressen, auch nach Weiterleitungen."""
import socket

import pytest
import sicher_laden
from sicher_laden import UnsichereAdresse, pruefe_url

DNS = {"oeffentlich.example": ["93.184.216.34"], "anderer.example": ["93.184.216.35"], "intern.example": ["192.168.1.10"],
       "gemischt.example": ["93.184.216.34", "10.0.0.1"], "v6intern.example": ["fd00::1"],
       "gemappt.example": ["::ffff:127.0.0.1"]}


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    def getaddrinfo(host, port, *a, **k):
        if host not in DNS:
            raise socket.gaierror("unbekannt")
        return [(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
                for ip in DNS[host]]
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize("url", ["https://oeffentlich.example/x.pdf", "http://93.184.216.34/", "https://[2606:4700::1]/"])
def test_oeffentlich_erlaubt(url):
    pruefe_url(url)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost.invalid/", "http://10.1.2.3:8200/v1/secret", "http://169.254.169.254/latest",
    "http://[::1]/", "http://100.64.0.1/", "https://intern.example/", "https://gemischt.example/",
    "https://v6intern.example/", "https://gemappt.example/", "file:///etc/passwd", "ftp://oeffentlich.example/",
    "http:///ohne-host", "http://0.0.0.0/"])
def test_intern_abgelehnt(url):
    with pytest.raises(UnsichereAdresse):
        pruefe_url(url)


class Antwort:
    def __init__(self, url, status=200, headers=None, body=b""):
        self.url, self.status_code, self.headers, self.body = url, status, headers or {}, body
        self.is_redirect = status in (301, 302, 303, 307, 308)

    def iter_content(self, n):
        yield self.body

    def close(self):
        pass


class Sitzung:
    def __init__(self, antworten):
        self.antworten, self.abgerufen = antworten, []

    def get(self, url, **kw):
        assert kw["allow_redirects"] is False
        self.abgerufen.append(url)
        return self.antworten[url]


def test_weiterleitung_nach_intern_wird_nicht_abgerufen():
    s = Sitzung({"https://oeffentlich.example/a": Antwort("https://oeffentlich.example/a", 302,
                                                          {"location": "http://10.0.0.5/admin"})})
    with pytest.raises(UnsichereAdresse):
        sicher_laden.get("https://oeffentlich.example/a", s)
    assert s.abgerufen == ["https://oeffentlich.example/a"]


def test_weiterleitung_oeffentlich_und_inhalt():
    s = Sitzung({"https://oeffentlich.example/a": Antwort("https://oeffentlich.example/a", 301, {"location": "/b.pdf"}),
                 "https://oeffentlich.example/b.pdf": Antwort("https://oeffentlich.example/b.pdf", body=b"%PDF-1.7")})
    r = sicher_laden.get("https://oeffentlich.example/a", s)
    assert r.url.endswith("/b.pdf")
    assert r._content == b"%PDF-1.7"


def test_groessenlimit():
    s = Sitzung({"https://oeffentlich.example/g": Antwort("https://oeffentlich.example/g", body=b"x" * 100)})
    with pytest.raises(ValueError, match="größer"):
        sicher_laden.get("https://oeffentlich.example/g", s, max_bytes=10)


def test_zu_viele_weiterleitungen():
    u = "https://oeffentlich.example/schleife"
    s = Sitzung({u: Antwort(u, 302, {"location": u})})
    with pytest.raises(sicher_laden.ZuVieleWeiterleitungen):
        sicher_laden.get(u, s)
    assert len(s.abgerufen) == sicher_laden.MAX_WEITERLEITUNGEN + 1


def test_anmeldedaten_nicht_an_fremden_host():
    s = Sitzung({"https://oeffentlich.example/a": Antwort("https://oeffentlich.example/a", 302,
                                                          {"location": "https://anderer.example/b"}),
                 "https://anderer.example/b": Antwort("https://anderer.example/b", body=b"ok")})
    gesehen = []
    get = s.get
    s.get = lambda url, **kw: (gesehen.append(kw.get("headers")), get(url, **kw))[1]
    sicher_laden.get("https://oeffentlich.example/a", s, headers={"Authorization": "x", "User-Agent": "y"})
    assert gesehen == [{"Authorization": "x", "User-Agent": "y"}, {"User-Agent": "y"}]
