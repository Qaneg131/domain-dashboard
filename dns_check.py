#!/usr/bin/env python3
"""Check DNS cong (ground truth) qua DNS-over-HTTPS — khong can key.

doh_ns(domain): NS hien tai tren DNS cong (1.1.1.1). Day la cach chac
chan nhat de biet domain da tro NS dung chua — khoi phai load lai trang
Manage o Namecheap roi doan.

Du phong (2026-12-25): may Windows cua user khong verify duoc chung
chi cua cloudflare-dns.com (SSL CERTIFICATE_VERIFY_FAILED — store CA
thieu issuer) trong khi api.cloudflare.com van binh thuong, nen buoc
"Check NS tren DNS" loi du NS da doi dung. doh_ns thu lan luot:
cloudflare-dns.com -> dns.google -> DNS UDP thuong (1.1.1.1, 8.8.8.8,
khong TLS). Phuong thuc nao chay duoc thi nho lai de cac lan sau dung
thang no, khoi tra gia thu lai tu dau. Chi khi dung base mac dinh moi
du phong; base truyen vao rieng (test mock) thi giu nguyen hanh vi cu:
1 lan, loi la bao.
"""
import json
import socket
import struct
import urllib.error
import urllib.parse
import urllib.request

DOH_BASE = "https://cloudflare-dns.com/dns-query"
DOH_FALLBACK_BASE = "https://dns.google/resolve"

# (loai, dia chi) theo thu tu uu tien; _PREFERRED la chi so cua phuong
# thuc vua chay duoc gan nhat (None = chua biet).
_METHODS = [("doh", DOH_BASE), ("doh", DOH_FALLBACK_BASE),
            ("udp", "1.1.1.1"), ("udp", "8.8.8.8")]
_PREFERRED = None


def _doh_query(domain, base):
    url = base + "?name=" + urllib.parse.quote(domain) + "&type=NS"
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/dns-json")
    with urllib.request.urlopen(req, timeout=15) as r:
        data = json.loads(r.read().decode())
    out = []
    for a in data.get("Answer", []) or []:
        if a.get("type") == 2:  # NS record
            v = (a.get("data") or "").strip().rstrip(".").lower()
            if v and v not in out:
                out.append(v)
    return out


def _parse_udp_response(data):
    """Doc NS record tu DNS response (UDP) — xu ly ca compression pointer."""
    if len(data) < 12:
        raise RuntimeError("DNS UDP: response qua ngan")
    _tid, _flags, qd, an, _ns, _ar = struct.unpack(">HHHHHH", data[:12])

    def read_name(pos):
        labels = []
        jumped = False
        end = pos
        while True:
            if pos >= len(data):
                raise RuntimeError("DNS UDP: name vuot response")
            length = data[pos]
            if length == 0:
                if not jumped:
                    end = pos + 1
                break
            if length & 0xC0 == 0xC0:  # compression pointer
                if pos + 1 >= len(data):
                    raise RuntimeError("DNS UDP: pointer hong")
                ptr = ((length & 0x3F) << 8) | data[pos + 1]
                if not jumped:
                    end = pos + 2
                jumped = True
                pos = ptr
                continue
            pos += 1
            labels.append(data[pos:pos + length].decode("ascii", "replace"))
            pos += length
        return ".".join(labels), end

    pos = 12
    for _ in range(qd):
        _, pos = read_name(pos)
        pos += 4  # QTYPE + QCLASS
    out = []
    for _ in range(an):
        _, pos = read_name(pos)
        if pos + 10 > len(data):
            break
        rtype, _rclass, _ttl, rdlen = struct.unpack(">HHIH", data[pos:pos + 10])
        pos += 10
        rdata_end = pos + rdlen
        if rtype == 2:  # NS
            name, _ = read_name(pos)
            v = name.strip().rstrip(".").lower()
            if v and v not in out:
                out.append(v)
        pos = rdata_end
    return out


def _udp_ns(domain, server):
    """Hoi NS bang DNS UDP thuong (cong 53) — khong TLS, khong chung chi."""
    tid = 0x1234
    header = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)  # RD=1, QD=1
    qname = b""
    for label in domain.rstrip(".").split("."):
        qname += bytes([len(label)]) + label.encode()
    qname += b"\x00"
    query = header + qname + struct.pack(">HH", 2, 1)  # QTYPE=NS, QCLASS=IN
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(5)
    try:
        sock.sendto(query, (server, 53))
        data, _ = sock.recvfrom(2048)
    finally:
        sock.close()
    return _parse_udp_response(data)


def doh_ns(domain, base=DOH_BASE):
    """Tra ve list NS dang hien tren DNS cong, vd ['brit.ns.cloudflare.com', ...]."""
    if base != DOH_BASE:
        # Base rieng (test mock): giu nguyen hanh vi cu, khong du phong.
        try:
            return _doh_query(domain, base)
        except (urllib.error.URLError, urllib.error.HTTPError,
                json.JSONDecodeError) as e:
            raise RuntimeError(f"DoH lookup that bai: {e}")
    global _PREFERRED
    order = list(range(len(_METHODS)))
    if _PREFERRED is not None:
        order.remove(_PREFERRED)
        order.insert(0, _PREFERRED)
    errors = []
    for i in order:
        kind, addr = _METHODS[i]
        try:
            result = _doh_query(domain, addr) if kind == "doh" \
                else _udp_ns(domain, addr)
        except Exception as e:
            errors.append(f"{kind} {addr}: {e}")
            continue
        _PREFERRED = i
        return result
    raise RuntimeError("DoH lookup that bai: " + " | ".join(errors))


def my_ip():
    """IP cong hien tai cua may — de biet whitelist IP nao o Namecheap API."""
    errors = []
    for url in ("https://api.ipify.org", "https://api64.ipify.org",
                "https://checkip.amazonaws.com"):
        try:
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.read().decode().strip()
        except Exception as e:
            errors.append(f"{url}: {e}")
    raise RuntimeError("Khong lay duoc IP cong: " + " | ".join(errors))
