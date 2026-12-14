# -*- coding: utf-8 -*-
# 一起看影院 m.yi7kan.com —— TVBox / FongMi 单文件 py 源
# 逆向要点（2026-11-25 实测）：
#   分类   /list/{tid}.html               1电影 2电视剧 3综艺 4动漫
#   分页   /list/{tid}-{page}.html        总页数在 <span class="num">1/1797</span>
#   详情   /gzplay/{id}.html
#   分集   /gzplay/{id}-{vfrom}-{vpart}.html  （vfrom=线路组, vpart=集序）
#   播放   真实播放页里 <script>var now="https://.../index.m3u8";var pn="gsm3u8"</script>
#           加密 HLS：AES-128 加密 + 分片在 gs.gszyi.com:999 非标端口。
#           精简盒子多数不支持 AES-128 解密/跨域 999 端口，直接give直链会黑屏。
#           → 用本地 HTTP 代理在 py 里解密分片，把加密 HLS 转成明文 HLS 给盒子播。
#   搜索   站内 search.php 有"系统安全验证"验证码，无法无凭证绕过；
#           searchContent 采用「翻分类列表前若干页做关键词匹配」的可用降级方案。
# 按用户偏好：单一 py / 有分类加分类 / 搜索域名 / 模块级转发 / 不生成 config。
import re
import time
import base64
import threading
import urllib.parse

try:
    from base.spider import Spider as SpiderBase
except Exception:
    class SpiderBase(object):
        pass

try:
    from Crypto.Cipher import AES as _CryptoAES
except Exception:
    _CryptoAES = None
try:
    from cryptography.hazmat.primitives.ciphers import Cipher as _CCipher, algorithms as _CAlgo, modes as _CMode
except Exception:
    _CCipher = None

SITE = "https://m.yi7kan.com"
UA = ("Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")
HEADERS = {"User-Agent": UA}

# 主分类（硬编码，init 零网络）
CATEGORIES = [
    {"type_id": "1", "type_name": "电影"},
    {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "综艺"},
    {"type_id": "4", "type_name": "动漫"},
]
# 二级分类（面包屑/面包分类里出现的高频子频道；作为 extend 筛选值）
SUB_TYPES = [
    ("剧情片", "12"), ("喜剧片", "13"), ("动作片", "14"), ("爱情片", "15"),
    ("科幻片", "16"), ("恐怖片", "17"), ("悬疑片", "18"), ("战争片", "19"),
    ("纪录片", "20"), ("国产剧", "21"), ("港台剧", "22"), ("欧美剧", "23"),
    ("日韩剧", "24"), ("综艺", "25"), ("动漫", "26"),
]

import urllib.request as _uq


def _http(url, referer=None, timeout=15, retries=2):
    """简单 GET：带 UA、可选 Referer、失败重试。返回 str 或 ''。"""
    hdr = dict(HEADERS)
    if referer:
        hdr["Referer"] = referer
    last = ""
    for _ in range(retries + 1):
        try:
            req = _uq.Request(url, headers=hdr)
            r = _uq.urlopen(req, timeout=timeout)
            data = r.read()
            enc = (r.headers.get("Content-Encoding") or "").lower()
            if "gzip" in enc:
                import gzip as _gz
                data = _gz.decompress(data)
            return data.decode("utf-8", "ignore")
        except Exception as e:
            last = str(e)
    return ""


def _http_bytes(url, referer=None, timeout=20, retries=1):
    """GET 二进制（分片/key），返回 bytes 或 b''。"""
    hdr = dict(HEADERS)
    if referer:
        hdr["Referer"] = referer
    for _ in range(retries + 1):
        try:
            req = _uq.Request(url, headers=hdr)
            r = _uq.urlopen(req, timeout=timeout)
            return r.read()
        except Exception:
            pass
    return b""


# ===== AES-128-CBC 解密（cryptography → pycryptodome → 纯 Python 兜底）=====
class _PureAES128:
    _S = (
        99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,
        173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
        4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,
        179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,
        77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,
        210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,
        238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,
        109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,
        75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,
        217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,
        187,22)
    _RCON = (0x00,0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1B,0x36)

    def __init__(self, key):
        s = self._S
        w = list(key)
        for i in range(4, 44):
            t0,t1,t2,t3 = w[-4],w[-3],w[-2],w[-1]
            if i % 4 == 0:
                t0,t1,t2,t3 = s[t1],s[t2],s[t3],s[t0]
                t0 ^= self._RCON[i // 4]
            b = (i-4)*4
            w.extend((w[b]^t0, w[b+1]^t1, w[b+2]^t2, w[b+3]^t3))
        self._rk = w

    @staticmethod
    def _mul(a, b):
        p = 0
        for _ in range(8):
            if b & 1: p ^= a
            hi = a & 0x80
            a = (a << 1) & 0xFF
            if hi: a ^= 0x1B
            b >>= 1
        return p

    def decrypt_block(self, block):
        s = list(block); rk = self._rk; SI = self._SI
        for i in range(16): s[i] ^= rk[160+i]
        for rnd in range(9, 0, -1):
            s = [s[0],s[13],s[10],s[7],s[4],s[1],s[14],s[11],s[8],s[5],s[2],s[15],s[12],s[9],s[6],s[3]]
            s = [SI[b] for b in s]
            off = rnd*16
            for i in range(16): s[i] ^= rk[off+i]
            for c in range(4):
                i = c*4; a,b,cc,d = s[i],s[i+1],s[i+2],s[i+3]
                s[i]   = self._mul(a,0x0E)^self._mul(b,0x0B)^self._mul(cc,0x0D)^self._mul(d,0x09)
                s[i+1] = self._mul(a,0x09)^self._mul(b,0x0E)^self._mul(cc,0x0B)^self._mul(d,0x0D)
                s[i+2] = self._mul(a,0x0D)^self._mul(b,0x09)^self._mul(cc,0x0E)^self._mul(d,0x0B)
                s[i+3] = self._mul(a,0x0B)^self._mul(b,0x0D)^self._mul(cc,0x09)^self._mul(d,0x0E)
        s = [s[0],s[13],s[10],s[7],s[4],s[1],s[14],s[11],s[8],s[5],s[2],s[15],s[12],s[9],s[6],s[3]]
        s = [SI[b] for b in s]
        for i in range(16): s[i] ^= rk[i]
        return bytes(s)

_PureAES128._SI = tuple({v:i for i,v in enumerate(_PureAES128._S)}[i] for i in range(256))


def _aes_cbc_decrypt(data, key, iv):
    if not data:
        return b""
    data = data[:len(data)//16*16]
    if not data:
        return b""
    if _CCipher is not None:
        try:
            d = _CCipher(_CAlgo.AES(key), _CMode.CBC(iv)).decryptor()
            return d.update(data) + d.finalize()
        except Exception:
            pass
    if _CryptoAES is not None:
        try:
            return _CryptoAES.new(key, _CryptoAES.MODE_CBC, iv).decrypt(data)
        except Exception:
            pass
    aes = _PureAES128(key)
    prev = iv.ljust(16, b"\0")[:16]
    out = bytearray()
    for i in range(0, len(data), 16):
        blk = data[i:i+16]
        dec = aes.decrypt_block(blk)
        out.extend(x ^ p for x, p in zip(dec, prev))
        prev = blk
    return bytes(out)


def _abs(url):
    if not url:
        return ""
    url = url.strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return SITE + url
    return url


def _img(url):
    """海报 URL 归一：转 https（盒子 WebView 在 https 页里加载 http 图会被当混合内容拦截，
    表现为 'Bad HTTP Status'），并排除 load.gif 之类的占位图。"""
    url = _abs(url)
    if not url or "load.gif" in url or "loading" in url.lower():
        return ""
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url


def _unescape(s):
    try:
        import html as _h
        return _h.unescape(s or "")
    except Exception:
        return s or ""


def _parse_list(html_text):
    """解析列表页 -> [(id, name, pic, remark)]"""
    out = []
    # 列表项常见形态: <a ... href="/gzplay/ID.html" title="NAME" data-original="PIC">
    for m in re.finditer(
        r'(<a[^>]*href="(/gzplay/(\d+)\.html)"[^>]*>)'
        r'([\s\S]{0,700}?)</a>', html_text
    ):
        wholetag, href, vid, inner = m.group(1), m.group(2), m.group(3), m.group(4)
        # 标题：优先 title=，其次 a 内文本
        nm = re.search(r'title="([^"]*)"', wholetag)
        if nm:
            name = nm.group(1)
        else:
            name = re.sub(r'<[^>]+>', '', inner).strip()
        # 图片：data-original 在 <a ...> 标签内；其次是 inline background
        pic = ""
        pm = re.search(r'data-original="([^"]+)"', wholetag) or re.search(r'data-original="([^"]+)"', inner) \
             or re.search(r'background:\s*url\(([^)]+)\)', inner)
        if pm:
            pic = _img(pm.group(1))
        remark = ""
        rm = re.search(r'class="[^"]*(?:note|remark|textbg)[^"]*"[^>]*>([^<]*)', inner)
        if rm:
            remark = rm.group(1).strip()
        out.append((vid, _unescape(name), pic, remark.strip()))
    # 去重保序
    seen = set()
    res = []
    for row in out:
        if row[0] in seen:
            continue
        seen.add(row[0])
        res.append(row)
    return res


def _total_pages(html_text):
    m = re.search(r'class="num"[^>]*>\s*\d+\s*/\s*(\d+)', html_text)
    if m:
        try:
            return max(1, int(m.group(1)))
        except Exception:
            pass
    nums = [int(x) for x in re.findall(r'/list/\d+-(\d+)\.html', html_text)]
    return max([1] + nums)


def _list_url(tid, page):
    if page <= 1:
        return SITE + "/list/%s.html" % tid
    return SITE + "/list/%s-%d.html" % (tid, page)


# ============================================================
# 本地 HLS 解密代理：把 AES-128 加密的 m3u8（分片在 :999 非标端口）
# 转成盒子可直接播的明文 HLS，绕开精简盒子不支持 AES/跨域的限制。
#   /pl.m3u8?u=<b64(m3u8url)>  返回重写后的明文清单（ts 指向 /ts）
#   /ts?u=<b64(tsurl)>&k=<b64(keyurl)>&iv=<hex>  返回解密后的明文分片
# ============================================================
import http.server as _httpserver

_PROXY = {"port": 0, "server": None, "lock": threading.Lock(), "cache": {}}
_KEY_CACHE = {}
_TS_RANGE = (10080, 10120)


def _b64e(s):
    if isinstance(s, str):
        s = s.encode("utf-8")
    return base64.urlsafe_b64encode(s).decode("ascii").rstrip("=")


def _b64d(s):
    s = str(s or "")
    s += "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s.encode("ascii"))


def _resolve_m3u8(m3u8_url):
    """拉取原始 m3u8，解析出 (key_url, iv_bytes, [(ts_url, title)])。"""
    txt = _http(m3u8_url, referer=SITE + "/", retries=1)
    if not txt or "#EXTM3U" not in txt:
        return None
    key_url = ""
    iv = bytes(16)
    km = re.search(r'#EXT-X-KEY:[^\n]*?URI="([^"]+)"', txt)
    im = re.search(r'#EXT-X-KEY:[^\n]*?IV=0x([0-9a-fA-F]+)', txt)
    if im:
        try:
            iv = bytes.fromhex(im.group(1)).ljust(16, b"\0")[:16]
        except Exception:
            iv = bytes(16)
    if km:
        key_url = urllib.parse.urljoin(m3u8_url, km.group(1))
    segs = []
    for line in txt.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            segs.append(urllib.parse.urljoin(m3u8_url, line))
    if not segs:
        return None
    return {"key": key_url, "iv": iv, "segs": segs}


def _get_key(key_url, m3u8_url):
    if not key_url:
        return bytes(16)
    if key_url in _KEY_CACHE:
        return _KEY_CACHE[key_url]
    b = _http_bytes(key_url, referer=m3u8_url, timeout=12)
    if len(b) >= 16:
        b = b[:16]
    else:
        b = b.ljust(16, b"\0")[:16]
    _KEY_CACHE[key_url] = b
    return b


class _ProxyHandler(_httpserver.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            pass

    def do_GET(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            qs = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
            path = parsed.path
            if path in ("/pl.m3u8", "/playlist.m3u8"):
                self._m3u8(qs)
            elif path == "/ts":
                self._seg(qs)
            else:
                self._send(404, b"not found", "text/plain")
        except Exception as e:
            self._send(500, str(e).encode("utf-8", "ignore"), "text/plain")

    def _m3u8(self, qs):
        try:
            u = _b64d(qs.get("u", "")).decode("utf-8")
        except Exception:
            self._send(400, b"bad u", "text/plain"); return
        info = _PROXY["cache"].get(u)
        if info is None:
            info = _resolve_m3u8(u)
            if info is None:
                self._send(502, b"m3u8 fetch failed", "text/plain"); return
            _PROXY["cache"][u] = info
        key_b64 = _b64e(info["key"]) if info["key"] else ""
        iv_hex = info["iv"].hex()
        lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:10",
                 "#EXT-X-MEDIA-SEQUENCE:0"]
        for seg in info["segs"]:
            lines.append("#EXTINF:10,")
            q = urllib.parse.urlencode({"u": _b64e(seg), "k": key_b64, "iv": iv_hex})
            lines.append("http://127.0.0.1:%d/ts?%s" % (_PROXY["port"], q))
        lines.append("#EXT-X-ENDLIST")
        body = "\n".join(lines).encode("utf-8")
        self._send(200, body, "application/vnd.apple.mpegurl")

    def _seg(self, qs):
        try:
            ts = _b64d(qs.get("u", "")).decode("utf-8")
            key_url = _b64d(qs.get("k", "")).decode("utf-8") if qs.get("k") else ""
            iv = bytes.fromhex(qs.get("iv", "") or "") if qs.get("iv") else bytes(16)
            iv = iv.ljust(16, b"\0")[:16]
        except Exception:
            self._send(400, b"bad param", "text/plain"); return
        data = _http_bytes(ts, referer=SITE + "/", timeout=25, retries=1)
        if not data:
            self._send(502, b"seg fetch failed", "text/plain"); return
        if key_url or qs.get("k"):
            key = _get_key(key_url, ts)
            data = _aes_cbc_decrypt(data, key, iv)
        self._send(200, data, "video/mp2t")


def _start_proxy_server():
    with _PROXY["lock"]:
        if _PROXY["port"]:
            return int(_PROXY["port"])
        for port in range(_TS_RANGE[0], _TS_RANGE[1]):
            try:
                srv = _httpserver.ThreadingHTTPServer(("127.0.0.1", port), _ProxyHandler)
            except OSError:
                continue
            srv.daemon_threads = True
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            _PROXY["port"] = port
            _PROXY["server"] = srv
            return port
    return 0


class Spider(SpiderBase):
    def init(self, extend=""):
        pass

    def homeContent(self, filter=False):
        result = {"class": [dict(c) for c in CATEGORIES], "filters": {}, "list": []}
        if filter:
            result["filters"] = {
                "1": {"type": {"key": "subtype", "name": "类型", "value": [
                    {"n": n, "v": v} for n, v in SUB_TYPES[:10]]}},
                "2": {"type": {"key": "subtype", "name": "类型", "value": [
                    {"n": n, "v": v} for n, v in SUB_TYPES[10:14]]}},
            }
        html_text = _http(SITE + "/")
        rows = _parse_list(html_text)
        # 首页右侧是纯文字排行榜(无配图)，只保留带海报的影片卡片，避免"海报也没有"
        rows = [r for r in rows if r[2]]
        result["list"] = [{"vod_id": v, "vod_name": n, "vod_pic": p,
                           "vod_remarks": r} for v, n, p, r in rows[:30]]
        return result

    def homeVideoContent(self):
        html_text = _http(SITE + "/")
        rows = _parse_list(html_text)
        rows = [r for r in rows if r[2]]
        return [{"vod_id": v, "vod_name": n, "vod_pic": p,
                 "vod_remarks": r} for v, n, p, r in rows[:30]]

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        url = _list_url(str(tid), page)
        html_text = _http(url, referer=SITE + "/")
        rows = _parse_list(html_text)
        videos = [{"vod_id": v, "vod_name": n, "vod_pic": p,
                   "vod_remarks": r} for v, n, p, r in rows]
        total = _total_pages(html_text)
        return {"list": videos, "page": page, "pagecount": total,
                "limit": len(videos) or 20, "total": total * 40}

    def detailContent(self, ids):
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) else str(ids)
        if vid.startswith("yjk:"):
            vid = vid[4:]
        html_text = _http(SITE + "/gzplay/%s.html" % vid, referer=SITE + "/")
        if not html_text:
            return {"list": []}
        name = ""
        mn = re.search(r'<h1>([^<]*)</h1>', html_text)
        if mn:
            name = _unescape(mn.group(1)).strip()
        pic = ""
        mp = re.search(r'class="videopic"[^>]*style="background:\s*url\(([^)]+)\)', html_text) \
             or re.search(r'background:\s*url\((https?://[^)]+\.(?:jpg|jpeg|png|webp))\)', html_text, re.I)
        if mp:
            pic = _img(mp.group(1))
        # 描述
        desc = ""
        md = re.search(r'<div class="[^"]*(?:desc|content)[^"]*"[^>]*>([\s\S]{0,1200}?)</div>', html_text)
        if md:
            desc = _unescape(re.sub(r'<[^>]+>', ' ', md.group(1)))
            desc = re.sub(r'\s+', ' ', desc).strip()[:500]
        # 线路组名
        groups = {}
        for m in re.finditer(r'<a class="option"[^>]*href="#playlist(\d+)"[^>]*title="([^"]*)"', html_text):
            groups[m.group(1)] = _unescape(m.group(2)).strip() or ("线路" + m.group(1))
        # 分集: <ul class="playlistlink-N list-ID">... <a title=名 href=/gzplay/ID-N-K.html>
        play_from = []
        play_url = []
        for um in re.finditer(r'<ul class="playlistlink-(\d+)[^"]*"[^>]*>([\s\S]*?)</ul>', html_text):
            vfrom, inner = um.group(1), um.group(2)
            flag = groups.get(vfrom, "线路" + vfrom)
            items = []
            for am in re.finditer(r'<a[^>]*title="([^"]*)"[^>]*href="(/gzplay/[^"]+)"', inner):
                title, href = _unescape(am.group(1)).strip(), am.group(2)
                if "APP" in title.upper() or "djs" in href or "scshow" in href:
                    continue
                # 播放 token: yjk:{vfrom}:{path}
                token = "yjk:" + vfrom + ":" + href.split("/gzplay/")[-1]
                items.append((title, token))
            if items:
                play_from.append(flag)
                play_url.append("#".join("%s$%s" % (t, u) for t, u in items))
        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": pic,
            "vod_content": desc,
            "vod_play_from": "$$$".join(play_from) if play_from else "一起看",
            "vod_play_url": "$$$".join(play_url) if play_url else "正片$yjk:0:%s-0-0.html" % vid,
        }
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        """站内搜索有验证码，降级为：翻各分类前若干页做标题关键词匹配。"""
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        kw = (key or "").strip().lower()
        videos = []
        if not kw:
            return {"list": [], "page": page, "pagecount": 1, "limit": 20, "total": 0}
        # 每个分类翻前 6 页，线程池并发抓取（站内搜索有验证码，只能这样降级）
        tasks = [(cat["type_id"], p) for cat in CATEGORIES for p in range(1, 7)]

        def _scan(task):
            tid, p = task
            html_text = _http(_list_url(tid, p), referer=SITE + "/", retries=1)
            if not html_text:
                return []
            return [row for row in _parse_list(html_text) if kw in row[1].lower()]

        try:
            import concurrent.futures as _cf
            with _cf.ThreadPoolExecutor(max_workers=8) as ex:
                for rows in ex.map(_scan, tasks):
                    for v, n, pic, r in rows:
                        videos.append({"vod_id": v, "vod_name": n,
                                       "vod_pic": pic, "vod_remarks": r})
        except Exception:
            for task in tasks:
                for v, n, pic, r in _scan(task):
                    videos.append({"vod_id": v, "vod_name": n,
                                   "vod_pic": pic, "vod_remarks": r})
        # 去重
        seen = set()
        uniq = []
        for v in videos:
            if v["vod_id"] in seen:
                continue
            seen.add(v["vod_id"])
            uniq.append(v)
        return {"list": uniq[:60], "page": page, "pagecount": 1,
                "limit": len(uniq[:60]) or 20, "total": len(uniq)}

    def playerContent(self, flag, id, vipFlags=None):
        token = str(id or "")
        if token.startswith("yjk:"):
            token = token[4:]
        # 丢弃线路前缀，只留 /gzplay/xxx.html 路径
        path = token.split(":")[-1]
        if path.startswith("http"):
            url = path
        else:
            url = SITE + (path if path.startswith("/") else "/gzplay/" + path)
        html_text = _http(url, referer=SITE + "/")
        m = re.search(r'var\s+now\s*=\s*"([^"]+)"', html_text)
        if not m:
            m = re.search(r'var\s+now\s*=\s*\'([^\']+)\'', html_text)
        playurl = _unescape(m.group(1)).strip() if m else ""
        if not playurl:
            return {"parse": 1, "playUrl": "", "url": url, "header": HEADERS}
        pn = ""
        mp = re.search(r'var\s+pn\s*=\s*"([^"]+)"', html_text)
        if mp:
            pn = mp.group(1)
        header = dict(HEADERS)
        # 加密 HLS / :999 分片 → 走本地解密代理，转成明文给盒子播
        if ".m3u8" in playurl.lower():
            port = _start_proxy_server()
            if port:
                q = urllib.parse.urlencode({"u": _b64e(playurl)})
                local = "http://127.0.0.1:%d/pl.m3u8?%s" % (port, q)
                return {"parse": 0, "playUrl": "", "url": local,
                        "header": {"User-Agent": UA}, "jx": 0}
        header["Referer"] = SITE + "/"
        return {"parse": 0, "playUrl": playurl, "url": playurl,
                "header": header}

    def localProxy(self, param):
        return None

    def destroy(self):
        pass


# ===== 模块级转发（用户偏好：单文件即可被 type:3 直接加载）=====
_singleton = None


def _gi():
    global _singleton
    if _singleton is None:
        _singleton = Spider()
        try:
            _singleton.init()
        except Exception:
            pass
    return _singleton


def init(*a, **k):
    return _gi().init(*a, **k)


def homeContent(filter=False):
    return _gi().homeContent(filter)


def homeVideoContent():
    return _gi().homeVideoContent()


def categoryContent(tid, pg="1", filter=False, extend=None):
    return _gi().categoryContent(tid, pg, filter, extend)


def detailContent(ids, flags=None):
    return _gi().detailContent(ids)


def searchContent(key, quick=False, pg="1"):
    return _gi().searchContent(key, quick, pg)


def playerContent(flag, id, vipFlags=None):
    return _gi().playerContent(flag, id, vipFlags)


def localProxy(param):
    return _gi().localProxy(param)


def destroy():
    global _singleton
    if _singleton is not None:
        try:
            _singleton.destroy()
        except Exception:
            pass
        _singleton = None


spider = Spider
