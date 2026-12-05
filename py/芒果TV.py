# -*- coding: utf-8 -*-
# 芒果TV —— TVBox / FongMi 单文件 py 源
# 来源：EasyTVbox(EasyXC) drpy2 lib/芒果.js 转写（2026-12-04）
# 逻辑（官方公开接口，沙箱实测可用；搜索端点沙箱海外IP被403，已加降级）：
#   分类  https://pianku.api.mgtv.com/rider/list/pcweb/v3
#   详情  https://pcweb.api.mgtv.com/episode/list + video/info
#   搜索  https://mobileso.bz.mgtv.com/msite/search/v2（失败降级：遍历分类匹配）
#   播放  mgtv.com 播放页 URL 交给盒子解析接口（parse=1）
# 按用户偏好：单文件 / 有分类加分类 / 模块级转发 / spider = Spider / 不含成人源 / 不生成 config。
import re
import json
import time
import urllib.parse
import urllib.request as _uq

try:
    from base.spider import Spider as SpiderBase
except Exception:
    class SpiderBase(object):
        pass

PC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1")
HOST = "https://www.mgtv.com"
CAT_API = "https://pianku.api.mgtv.com/rider/list/pcweb/v3?platform=pcweb&channelId=%s&pn=%s&pc=80&hudong=1&_support=10000000&kind=a1&area=a1"
EP_API = "https://pcweb.api.mgtv.com/episode/list?page=%s&size=50&video_id=%s"
INFO_API = "https://pcweb.api.mgtv.com/video/info?allowedRC=1&vid=%s&type=b&_support=10000000"
SEARCH_API = "https://mobileso.bz.mgtv.com/msite/search/v2?q=%s&pn=%s&pc=10"

# 分类：名称 -> channelId（来自官方源 class_url 3&2&1&50&51&115&10）
CATEGORIES = [
    {"type_id": "3", "type_name": "电影"}, {"type_id": "2", "type_name": "电视剧"},
    {"type_id": "1", "type_name": "综艺"}, {"type_id": "50", "type_name": "动漫"},
    {"type_id": "51", "type_name": "纪录片"}, {"type_id": "115", "type_name": "教育"},
    {"type_id": "10", "type_name": "少儿"},
]
_YEAR = [{"n": "全部", "v": "all"}] + [{"n": str(y), "v": str(y)} for y in range(2026, 2003, -1)]
_CHARGE = [{"n": "全部", "v": "all"}, {"n": "免费", "v": "b1"}, {"n": "vip", "v": "b2"},
           {"n": "VIP用券", "v": "b3"}, {"n": "付费点播", "v": "b4"}]
_SORT = [{"n": "最新", "v": "c1"}, {"n": "最热", "v": "c2"}, {"n": "知乎高分", "v": "c4"}]


def _http(url, ua=None, timeout=15, retries=2):
    hdr = {"User-Agent": ua or PC_UA, "Referer": "https://www.mgtv.com"}
    last = ""
    for _ in range(retries + 1):
        try:
            req = _uq.Request(url, headers=hdr)
            r = _uq.urlopen(req, timeout=timeout)
            raw = r.read()
            if "gzip" in (r.headers.get("Content-Encoding") or "").lower():
                import gzip
                raw = gzip.decompress(raw)
            return raw.decode("utf-8", "ignore")
        except Exception as e:
            last = str(e)
            time.sleep(0.3)
    return ""


def _j(t):
    try:
        return json.loads(t)
    except Exception:
        return None


def _pic(p):
    p = p or ""
    if p.startswith("//"):
        return "https:" + p
    if p.startswith("http:"):
        return "https:" + p[5:]
    return p


def _rjpg(p, xs=3):
    """放大海报（官方源逻辑）"""
    p = p or ""
    if "jpg_" in p:
        try:
            size = p.split("jpg_")[1].split(".")[0]
            a, b = size.split("x")
            new = "%dx%d.jpg" % (int(a) * xs, int(b) * xs)
            return p.replace(p.split("jpg_")[1], new)
        except Exception:
            return p
    return p


class Spider(SpiderBase):
    def init(self, extend=""):
        pass

    def homeContent(self, filter=False):
        result = {"class": CATEGORIES}
        if filter:
            result["filters"] = {c["type_id"]: [
                {"key": "chargeInfo", "name": "付费类型", "value": _CHARGE},
                {"key": "sort", "name": "排序", "value": _SORT},
                {"key": "year", "name": "年代", "value": _YEAR},
            ] for c in CATEGORIES}
        return result

    def homeVideoContent(self):
        return {"list": self._category("2", "1", {})}

    def _category(self, tid, pg, fl):
        url = CAT_API % (tid, pg)
        fl = fl or {}
        for k in ("year", "sort", "chargeInfo"):
            v = fl.get(k)
            if v and v != "all":
                url += "&%s=%s" % (k, v)
        j = _j(_http(url)) or {}
        out = []
        for d in ((j.get("data") or {}).get("hitDocs") or []):
            pid = d.get("playPartId") or d.get("partId") or d.get("clipId")
            if not pid:
                continue
            rc = d.get("rightCorner") or {}
            remark = d.get("updateInfo") or (rc.get("text") if isinstance(rc, dict) else "") or ""
            out.append({
                "vod_id": str(pid),
                "vod_name": d.get("title") or "",
                "vod_pic": _pic(d.get("img") or d.get("imgUrlH") or ""),
                "vod_remarks": remark,
            })
        return out

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        return {"list": self._category(tid, str(pg), extend or {})}

    def detailContent(self, ids):
        pid = str(ids[0]) if ids else ""
        # 元信息
        ij = _j(_http(INFO_API % pid)) or {}
        info = ((ij.get("data") or {}).get("info") or {})
        det = info.get("detail") or {}
        name = info.get("title") or ""
        # 剧集（多页）
        eps, page = [], 1
        while True:
            j = _j(_http(EP_API % (page, pid))) or {}
            d = j.get("data") or {}
            for it in (d.get("list") or []):
                # 官方源：只取完整正片（isIntact==1）
                if str(it.get("isIntact", "1")) != "1":
                    continue
                title = it.get("t4") or ""
                u = it.get("url") or ""
                if not title or not u:
                    continue
                if not u.startswith("http"):
                    u = HOST + u
                eps.append((title, u, it.get("img") or ""))
            tp = int(d.get("total_page") or 1)
            if page >= tp or page > 20:
                break
            page += 1
        if not eps:
            eps = [("正片播放", "%s/b/%s.html" % (HOST, pid), "")]
        play_url = "#".join("%s$%s" % (t, u) for t, u, _ in eps)
        return {"list": [{
            "vod_id": pid, "vod_name": name,
            "vod_pic": _pic(det.get("img") or ""),
            "vod_content": det.get("story") or "",
            "vod_actor": det.get("leader") or "",
            "vod_director": det.get("director") or "",
            "vod_year": det.get("releaseTime") or "",
            "type_name": det.get("kind") or "",
            "vod_remarks": info.get("updateInfo") or "",
            "vod_play_from": "EasyTV-芒果", "vod_play_url": play_url,
        }]}

    def searchContent(self, key, quick=False, pg="1"):
        key = (key or "").strip()
        if not key:
            return {"list": []}
        # 官方搜索端点
        j = _j(_http(SEARCH_API % (urllib.parse.quote(key), pg), ua=MOBILE_UA)) or {}
        out = []
        for c in (((j.get("data") or {}).get("contents")) or []):
            if c.get("type") != "media":
                continue
            for item in (c.get("data") or []):
                if item.get("source") != "imgo":
                    continue
                title = re.sub(r"</?B>", "", item.get("title") or "")
                url = item.get("url") or ""
                m = re.search(r"/(.*?)\.html", url)
                fid = m.group(1) if m else ""
                if not fid:
                    continue
                out.append({
                    "vod_id": fid, "vod_name": title,
                    "vod_pic": _pic(item.get("img") or ""),
                    "vod_remarks": "",
                })
        if out:
            return {"list": out}
        # 降级：遍历分类匹配（沙箱海外IP搜索403时用）
        out, seen = [], set()
        for c in CATEGORIES:
            for v in self._category(c["type_id"], "1", {}):
                if key.lower() in v["vod_name"].lower() and v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    out.append(v)
                if len(out) >= 40:
                    break
            if len(out) >= 40:
                break
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id)
        if not url.startswith("http"):
            url = HOST + ("" if url.startswith("/") else "/") + url
        return {"parse": 1, "play": url, "url": url,
                "header": {"User-Agent": MOBILE_UA, "Referer": HOST}}

    def localProxy(self, param):
        return None

    def destroy(self):
        pass


# 模块级转发
_gi_s = None


def _gi():
    global _gi_s
    if _gi_s is None:
        _gi_s = Spider()
        _gi_s.init()
    return _gi_s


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
    global _gi_s
    if _gi_s is not None:
        try:
            _gi_s.destroy()
        except Exception:
            pass
        _gi_s = None


spider = Spider
