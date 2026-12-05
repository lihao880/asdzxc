# -*- coding: utf-8 -*-
# 爱奇艺 —— TVBox / FongMi 单文件 py 源
# 来源：EasyTVbox(EasyXC) drpy2 lib/爱奇艺.js 转写（2026-12-04）
# 逻辑（官方公开接口，沙箱实测可用）：
#   分类  https://pcw-api.iqiyi.com/search/recommend/list (频道1/4用 search/video/videolists)
#   搜索  https://search.video.iqiyi.com/o
#   详情  https://pcw-api.iqiyi.com/video/video/videoinfowithuser/{aid}
#         剧集：channelId=6 走 album/source/svlistinfo，其余走 albums/album/avlistinfo
#   播放  iqiyi.com 播放页 URL 交给盒子解析接口（parse=1）
# 按用户偏好：单文件 / 有分类加分类 / 模块级转发 / spider = Spider / 不含成人源 / 不生成 config。
import re
import json
import time
import urllib.request as _uq

try:
    from base.spider import Spider as SpiderBase
except Exception:
    class SpiderBase(object):
        pass

MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1")
PC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
API = "https://pcw-api.iqiyi.com"
SEARCH_API = "https://search.video.iqiyi.com/o?if=html5&key=**&pageNum=fypage&pos=1&pageSize=24&site=iqiyi"

CATEGORIES = [
    {"type_id": "2", "type_name": "电视剧"}, {"type_id": "35", "type_name": "短剧"},
    {"type_id": "1", "type_name": "电影"}, {"type_id": "6", "type_name": "综艺"},
    {"type_id": "15", "type_name": "少儿"}, {"type_id": "4", "type_name": "动漫"},
    {"type_id": "37", "type_name": "漫剧"}, {"type_id": "3", "type_name": "纪录片"},
    {"type_id": "31", "type_name": "知识"},
]
_SORT = [{"n": "全部", "v": ""}, {"n": "热播榜", "v": 11}, {"n": "好评榜", "v": 8}, {"n": "新上线", "v": 4}]
_PAY = [{"n": "全部", "v": ""}, {"n": "免费", "v": 0}, {"n": "会员", "v": 1}, {"n": "付费", "v": 2}]
_YEARS = [{"n": "全部", "v": ""}] + [{"n": str(y), "v": y} for y in range(2026, 2016, -1)] + [
    {"n": "2016-2011", "v": "2011_2016"}, {"n": "2010-2000", "v": "2000_2010"}]
# 类型筛选（各频道）——取官方源主要项
_TYPES = {
    "1": [{"n": "全部", "v": ""}, {"n": "喜剧", "v": 8}, {"n": "爱情", "v": 6}, {"n": "动作", "v": 11},
          {"n": "悬疑", "v": 289}, {"n": "科幻", "v": 9}, {"n": "恐怖", "v": 10}, {"n": "犯罪", "v": 291}],
    "2": [{"n": "全部", "v": ""}, {"n": "古装", "v": 24}, {"n": "言情", "v": 20}, {"n": "都市", "v": 24064},
          {"n": "悬疑", "v": 32}, {"n": "武侠", "v": 23}, {"n": "喜剧", "v": 135}],
    "3": [{"n": "全部", "v": ""}, {"n": "人文", "v": 70}, {"n": "历史", "v": 74}, {"n": "军事", "v": 72}, {"n": "美食", "v": 33908}],
    "4": [{"n": "全部", "v": ""}, {"n": "热血", "v": 30232}, {"n": "搞笑", "v": 30230}, {"n": "恋爱", "v": 30243}],
    "6": [{"n": "全部", "v": ""}, {"n": "真人秀", "v": 2224}, {"n": "脱口秀", "v": 2118}, {"n": "音乐", "v": 33163}],
}


def _http(url, ua=None, timeout=15, retries=2):
    hdr = {"User-Agent": ua or MOBILE_UA, "Referer": "https://www.iqiyi.com"}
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


def _pic(p, size="390_520"):
    p = p or ""
    if ".jpg" in p:
        p = p.replace(".jpg", "_%s.jpg?caplist=jpg,webp" % size, 1)
    if p.startswith("//"):
        return "https:" + p
    if p.startswith("http:"):
        return "https:" + p[5:]
    return p


class Spider(SpiderBase):
    def init(self, extend=""):
        pass

    def homeContent(self, filter=False):
        result = {"class": CATEGORIES}
        if filter:
            result["filters"] = {}
            for c in CATEGORIES:
                tid = c["type_id"]
                fl = [{"key": "mode", "name": "综合排序", "value": _SORT},
                      {"key": "is_purchase", "name": "全部资费", "value": _PAY}]
                if tid in _TYPES:
                    fl.append({"key": "three_category_id", "name": "类型", "value": _TYPES[tid]})
                if tid not in ("15", "31"):
                    fl.append({"key": "year", "name": "全部年份", "value": _YEARS})
                result["filters"][tid] = fl
        return result

    def homeVideoContent(self):
        return {"list": self._category("2", "1", {})}

    def _category(self, cate, pg, fl):
        # 频道1/4 → videolists（官方源做法）
        if cate in ("1", "4"):
            url = "%s/search/video/videolists?pageNum=%s&pageSize=24&channel_id=%s" % (API, pg, cate)
            # 附加筛选
            for k, v in (fl or {}).items():
                if v not in ("", None):
                    url += "&%s=%s" % (k, v)
        else:
            url = "%s/search/recommend/list?channel_id=%s&data_type=1&page_id=%s&ret_num=24" % (API, cate, pg)
            region = (fl or {}).get("region")
            if region:
                url = url.replace("channel_id=", "three_category_id=%s&channel_id=" % region)
            for k, v in (fl or {}).items():
                if v not in ("", None) and k != "region":
                    key = "market_release_date_level" if k == "year" else k
                    url += "&%s=%s" % (key, v)
        txt = _http(url)
        j = _j(txt) or {}
        if j.get("code") == "A00003":  # 官方源：切换 PC UA 重试
            j = _j(_http(url, ua=PC_UA)) or {}
        out = []
        for data in ((j.get("data") or {}).get("list") or []):
            vid = data.get("albumId") or data.get("tvId")
            if not vid:
                continue
            cid = data.get("channelId")
            desc = ""
            if cid == 1:
                desc = (("%s分\t" % data["score"]) if data.get("score") else "") + (data.get("duration") or "")
            elif cid in (2, 4, 35, 15, 37):
                if data.get("latestOrder") == data.get("videoCount"):
                    desc = (("%s分\t" % data["score"]) if data.get("score") else "") + "%s集全" % data.get("latestOrder")
                else:
                    desc = (("%s分\t" % data["score"]) if data.get("score") else "") + "%s/%s集" % (data.get("latestOrder"), data.get("videoCount"))
            elif cid == 6:
                desc = "%s期" % data.get("period")
            else:
                desc = data.get("focus") or ""
            out.append({
                "vod_id": "%s$%s" % (cate, vid),
                "vod_name": data.get("name") or "",
                "vod_pic": _pic(data.get("imageUrl") or ""),
                "vod_remarks": desc,
            })
        return out

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        return {"list": self._category(tid, str(pg), extend or {})}

    def detailContent(self, ids):
        raw = str(ids[0]) if ids else ""
        cate, aid = (raw.split("$", 1) if "$" in raw else ("", raw))
        j = _j(_http("%s/video/video/videoinfowithuser/%s?agent_type=1&authcookie=&subkey=%s&subscribe=1" % (API, aid, aid))) or {}
        d = j.get("data") or {}
        if not d.get("name"):
            aid = raw.split("$")[-1]
            j = _j(_http("%s/video/video/videoinfowithuser/%s?agent_type=1&authcookie=&subkey=%s&subscribe=1" % (API, aid, aid))) or {}
            d = j.get("data") or {}
        name = d.get("name") or ""
        cats = [c.get("name") for c in (d.get("categories") or []) if c.get("name")]
        try:
            actors = ",".join([p.get("name") for p in (d.get("people") or {}).get("main_charactor", []) if p.get("name")])
        except Exception:
            actors = ""
        if d.get("latestOrder"):
            remarks = "类型:%s\t评分：%s\n更新至：第%s集(期)/共%s集(期)" % (
                "\t".join(cats[:3]), d.get("score") or "", d.get("latestOrder"), d.get("videoCount"))
        else:
            remarks = "类型:%s\t评分：%s%s" % ("\t".join(cats[:3]), d.get("score") or "", d.get("period") or "")
        area = "%s\n资费：%s\n地区：%s" % (d.get("focus") or "", "VIP" if d.get("payMark") == 1 else "免费", d.get("areas") or "")

        playlists = []
        cid = d.get("channelId")
        if cid == 1:
            playlists = [{"t": d.get("shortTitle") or "正片", "u": d.get("playUrl") or "", "desc": d.get("focus") or d.get("period") or ""}]
        elif cid == 6:
            qs = (d.get("period") or "").split("-")[0]
            lj = _j(_http("%s/album/source/svlistinfo?cid=6&sourceid=%s&timelist=%s" % (API, d.get("albumId") or aid, qs))) or {}
            for it in (((lj.get("data") or {}).get(qs)) or []):
                playlists.append({"t": it.get("shortTitle") or "", "u": it.get("playUrl") or "", "desc": it.get("focus") or it.get("period") or ""})
        else:
            url = "%s/albums/album/avlistinfo?aid=%s&size=200&page=1" % (API, d.get("albumId") or aid)
            lj = _j(_http(url)) or {}
            ld = lj.get("data") or {}
            playlists = ld.get("epsodelist") or []
            total = int(ld.get("total") or 0)
            if total > 200:
                p = 2
                while p <= total // 200 + 1:
                    mp = _j(_http("%s/albums/album/avlistinfo?aid=%s&size=200&page=%d" % (API, d.get("albumId") or aid, p))) or {}
                    playlists += (mp.get("data") or {}).get("epsodelist") or []
                    p += 1
            playlists = [{"t": (it.get("shortTitle") or "第%s集" % it.get("order")),
                          "u": it.get("playUrl") or "",
                          "desc": it.get("subtitle") or it.get("focus") or it.get("period") or ""} for it in playlists]
        play_url = "#".join("%s$%s" % (it["t"] or "第%s集" % (i + 1), it["u"])
                            for i, it in enumerate(playlists) if it.get("u"))
        return {"list": [{
            "vod_id": aid, "vod_name": name,
            "vod_pic": _pic(d.get("imageUrl") or "", "579_772"),
            "vod_content": d.get("description") or "",
            "vod_actor": actors, "vod_remarks": remarks,
            "vod_area": area, "type_name": ",".join(cats),
            "vod_play_from": "爱奇艺", "vod_play_url": play_url,
        }]}

    def searchContent(self, key, quick=False, pg="1"):
        import urllib.parse
        url = SEARCH_API.replace("**", urllib.parse.quote(key)).replace("fypage", str(pg))
        j = _j(_http(url)) or {}
        out = []
        for doc in (((j.get("data") or {}).get("docinfos")) or []):
            a = doc.get("albumDocInfo") or {}
            if not a.get("albumId"):
                continue
            out.append({
                "vod_id": "%s$%s" % (a.get("channel") or "", a["albumId"]),
                "vod_name": a.get("albumTitle") or "",
                "vod_pic": _pic(a.get("albumVImage") or ""),
                "vod_remarks": a.get("tvFocus") or a.get("channel") or "",
            })
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None):
        if not str(id).startswith("http"):
            id = "https://www.iqiyi.com/v_%s.html" % id
        return {"parse": 1, "play": id, "url": id, "header": {"User-Agent": PC_UA}}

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
