# -*- coding: utf-8 -*-
# 哔哩影视(B站) —— TVBox / FongMi 单文件 py 源
# 来源：EasyTVbox(EasyXC) drpy2 lib/B站.js 转写（2026-12-04）
# 逻辑（官方公开接口，沙箱实测可用；搜索端点沙箱撞风控，已加降级）：
#   首页  pgc/web/rank/list + pgc/season/rank/web/list（排行榜）
#   分类  pgc/season/index/result（tampered 无 cookie 时降级排行榜）
#   搜索  x/web-interface/search/type（撞风控时降级遍历排行榜）
#   详情  pgc/view/web/season（剧集过滤预告，播放页 ep link + parse=1）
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

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API = "https://api.bilibili.com"
CATEGORIES = [
    {"type_id": "1", "type_name": "番剧"}, {"type_id": "4", "type_name": "国创"},
    {"type_id": "2", "type_name": "电影"}, {"type_id": "5", "type_name": "电视剧"},
    {"type_id": "3", "type_name": "纪录片"}, {"type_id": "7", "type_name": "综艺"},
]
_TYPE_FILTER = [{"n": "番剧", "v": "1"}, {"n": "国创", "v": "4"}, {"n": "电影", "v": "2"},
                {"n": "电视剧", "v": "5"}, {"n": "纪录片", "v": "3"}, {"n": "综艺", "v": "7"}]
_ORDER = [{"n": "播放数量", "v": "2"}, {"n": "更新时间", "v": "0"}, {"n": "最高评分", "v": "4"},
          {"n": "弹幕数量", "v": "1"}, {"n": "追看人数", "v": "3"}, {"n": "开播时间", "v": "5"}]
_PAYS = [{"n": "全部", "v": "-1"}, {"n": "免费", "v": "1"}, {"n": "付费", "v": "2,6"}, {"n": "大会员", "v": "4,6"}]


def _http(url, timeout=15, retries=2):
    hdr = {"User-Agent": UA, "Referer": "https://www.bilibili.com"}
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


def _zh(num):
    try:
        n = float(num)
    except Exception:
        return str(num)
    if n > 1e8:
        return "%.2f亿" % (n / 1e8)
    if n > 1e4:
        return "%.2f万" % (n / 1e4)
    return str(int(n))


class Spider(SpiderBase):
    def init(self, extend=""):
        pass

    def homeContent(self, filter=False):
        result = {"class": CATEGORIES}
        if filter:
            result["filters"] = {c["type_id"]: [
                {"key": "tid", "name": "分类", "value": _TYPE_FILTER},
                {"key": "order", "name": "排序", "value": _ORDER},
                {"key": "season_status", "name": "付费", "value": _PAYS},
            ] for c in CATEGORIES}
        return result

    def homeVideoContent(self):
        return {"list": self._rank(1, 1)}

    def _parse_vods(self, lst):
        out = []
        for v in (lst or []):
            title = (v.get("title") or "").strip()
            if "预告" in title:
                continue
            sid = v.get("season_id")
            if not sid:
                continue
            remark = ""
            if v.get("new_ep"):
                remark = v["new_ep"].get("index_show") or ""
            elif v.get("pub_index"):
                remark = str(v.get("pub_index")) + " " + str(v.get("follows") or "").replace("系列", "")
            elif v.get("index_show"):
                remark = v.get("index_show") or ""
            out.append({
                "vod_id": str(sid), "vod_name": title,
                "vod_pic": _pic(v.get("cover") or ""), "vod_remarks": remark,
            })
        return out

    def _rank(self, tid, pg):
        # 官方源：season_type=1 用老接口，其余用新接口
        if str(tid) == "1":
            url = "%s/pgc/web/rank/list?season_type=1&pagesize=20&page=%s&day=3" % (API, pg)
        else:
            url = "%s/pgc/season/rank/web/list?season_type=%s&pagesize=20&page=%s&day=3" % (API, tid, pg)
        j = _j(_http(url)) or {}
        return self._parse_vods(((j.get("result") or {}).get("list")) or [])

    def _category(self, tid, pg, fl):
        fl = fl or {}
        order = fl.get("order") or "0"
        status = fl.get("season_status") or "-1"
        url = "%s/pgc/season/index/result?order=%s&pagesize=20&type=1&season_type=%s&page=%s&season_status=%s" % (
            API, order, tid, pg, status)
        j = _j(_http(url)) or {}
        out = self._parse_vods(((j.get("result") or {}).get("list")) or [])
        if out:
            return out
        # 降级：用排行榜
        return self._rank(tid, pg)

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        return {"list": self._category(tid, str(pg), extend or {})}

    def detailContent(self, ids):
        sid = str(ids[0]) if ids else ""
        j = _j(_http("%s/pgc/view/web/season?season_id=%s" % (API, sid))) or {}
        r = j.get("result") or {}
        if not r.get("title"):
            return {"list": []}
        stat = r.get("stat") or {}
        status = "弹幕: %s\t点赞: %s\t投币: %s\t追番追剧: %s" % (
            _zh(stat.get("danmakus")), _zh(stat.get("likes")), _zh(stat.get("coins")), _zh(stat.get("favorites")))
        rating = r.get("rating") or {}
        score = ("评分: %s\t%s" % (rating.get("score"), r.get("subtitle") or "")) if rating.get("score") else ("暂无评分\t%s" % (r.get("subtitle") or ""))
        areas = [a.get("name") for a in (r.get("areas") or []) if a.get("name")]
        new_ep = r.get("new_ep") or {}
        publish = r.get("publish") or {}
        eps = []
        for e in (r.get("episodes") or []):
            title = e.get("title") or ""
            badge = e.get("badge") or ""
            if "预告" in title or "预告" in badge:
                continue
            part = "%s %s[%s]" % (title, e.get("long_title") or "", badge)
            link = e.get("link") or ""
            if not link:
                link = "https://www.bilibili.com/bangumi/play/ep%s" % e.get("id")
            eps.append((part.strip(), link))
        play_url = "#".join("%s$%s" % (t, u) for t, u in eps)
        return {"list": [{
            "vod_id": sid, "vod_name": r.get("title") or "",
            "vod_pic": _pic(r.get("cover") or ""),
            "vod_content": r.get("evaluate") or "",
            "type_name": r.get("share_sub_title") or "",
            "vod_year": str(publish.get("pub_time") or "")[:4],
            "vod_area": ",".join(areas),
            "vod_actor": status, "vod_director": score,
            "vod_remarks": new_ep.get("desc") or "",
            "vod_play_from": "B站", "vod_play_url": play_url,
        }]}

    def searchContent(self, key, quick=False, pg="1"):
        key = (key or "").strip()
        if not key:
            return {"list": []}
        q = urllib.parse.quote(key)
        out, seen = [], set()

        def clean(s):
            s = re.sub(r"<[^>]+>", "", s or "")
            for a, b in (("&quot;", '"'), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">")):
                s = s.replace(a, b)
            return s.strip()

        for stype in ("media_bangumi", "media_ft"):
            url = "%s/x/web-interface/search/type?search_type=%s&keyword=%s&page=%s" % (API, stype, q, pg)
            j = _j(_http(url)) or {}
            if j.get("code") != 0:
                continue
            for v in (((j.get("data") or {}).get("result")) or []):
                title = clean(v.get("title"))
                remark = clean(v.get("index_show") or "")
                if "预告" in title or "预告" in remark:
                    continue
                sid = v.get("season_id")
                if not sid or str(sid) in seen:
                    continue
                seen.add(str(sid))
                out.append({
                    "vod_id": str(sid), "vod_name": title,
                    "vod_pic": _pic(v.get("cover") or ""), "vod_remarks": remark,
                })
        if out:
            return {"list": out}
        # 降级：遍历各分类排行榜匹配
        for tid in ["1", "4", "2", "5", "3", "7"]:
            for v in self._rank(tid, "1"):
                if key.lower() in v["vod_name"].lower() and v["vod_id"] not in seen:
                    seen.add(v["vod_id"])
                    out.append(v)
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None):
        url = str(id)
        if not url.startswith("http"):
            url = "https://www.bilibili.com/bangumi/play/ep%s" % url
        return {"parse": 1, "play": url, "url": url, "header": {"User-Agent": UA}}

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
