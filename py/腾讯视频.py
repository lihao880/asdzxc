# -*- coding: utf-8 -*-
# 腾讯视频 —— TVBox / FongMi 单文件 py 源
# 来源：EasyTVbox(EasyXC) drpy2 lib/腾讯.js 转写（2026-12-04）
# 逻辑（均来自官方公开接口，沙箱实测可用）：
#   分类  POST https://pbaccess.video.qq.com/trpc.multi_vector_layout.mvl_controller.MVLPageHTTPService/getMVLPage
#   搜索  POST https://pbaccess.video.qq.com/trpc.videosearch.mobile_search.MultiTerminalSearch/MbSearch
#   详情  https://node.video.qq.com/x/api/float_vinfo2?cid=xxx  +  union.video.qq.com 剧集列表
#   播放  详情给出的是 v.qq.com 播放页 URL，交给盒子解析接口（parse=1），与官方源 play_parse:true 一致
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
REFERER = "https://v.qq.com/"
SEARCH_API = "https://pbaccess.video.qq.com/trpc.videosearch.mobile_search.MultiTerminalSearch/MbSearch?vplatform=2"
PAGE_API = "https://pbaccess.video.qq.com/trpc.multi_vector_layout.mvl_controller.MVLPageHTTPService/getMVLPage?vversion_platform=16"
VINFO_API = "https://node.video.qq.com/x/api/float_vinfo2?cid="
UNION_API = "https://union.video.qq.com/fcgi-bin/data?otype=json&tid=1804&appid=20001238&appkey=6c03bbe9658448a4&union_platform=1&idlist="

# 频道 id（来自官方源）
CH = {"cartoon": "100119", "movie": "100173", "tv": "100113",
      "variety": "100109", "child": "100150", "doco": "100105"}
CATEGORIES = [
    {"type_id": "cartoon", "type_name": "动漫"},
    {"type_id": "movie", "type_name": "电影"},
    {"type_id": "tv", "type_name": "电视剧"},
    {"type_id": "variety", "type_name": "综艺"},
    {"type_id": "child", "type_name": "少儿"},
    {"type_id": "doco", "type_name": "纪录片"},
]
# 通用筛选（排序/类型/地区/年份/资费）——按官方源保留
SORT = [{"n": "最热", "v": "75"}, {"n": "最新上架", "v": "79"}, {"n": "高分好评", "v": "85"}]
ITYPE = [{"n": "全部", "v": "-1"}, {"n": "爱情", "v": "1"}, {"n": "都市", "v": "2"}, {"n": "青春", "v": "3"},
         {"n": "奇幻", "v": "4"}, {"n": "武侠", "v": "5"}, {"n": "古装", "v": "6"}, {"n": "科幻", "v": "7"},
         {"n": "喜剧", "v": "13"}, {"n": "悬疑", "v": "14"}, {"n": "刑侦", "v": "18"}]
IAREA = [{"n": "全部", "v": "-1"}, {"n": "内地", "v": "0"}, {"n": "中国香港", "v": "14"},
         {"n": "中国台湾", "v": "4"}, {"n": "美国", "v": "8"}, {"n": "韩国", "v": "5"}, {"n": "日本", "v": "10"}]
IYEAR = [{"n": "全部", "v": "-1"}, {"n": "2026", "v": "2026"}, {"n": "2025", "v": "2025"},
         {"n": "2024", "v": "2"}, {"n": "2023", "v": "3"}, {"n": "2022", "v": "4"}, {"n": "2021", "v": "5"}]
IPAY = [{"n": "全部", "v": "-1"}, {"n": "免费", "v": "1"}, {"n": "限免", "v": "2"}, {"n": "会员", "v": "3"}]
_YG = ("预告", "花絮", "片花", "特辑", "幕后", "采访", "制作", "MV", "主题曲")


def _http(url, body=None, referer=REFERER, timeout=15, retries=2):
    hdr = {"User-Agent": UA, "Origin": "https://v.qq.com", "Referer": referer or REFERER}
    data = None
    if body is not None:
        data = (body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8"))
        hdr["Content-Type"] = "application/json"
    last = ""
    for _ in range(retries + 1):
        try:
            req = _uq.Request(url, data=data, headers=hdr, method="POST" if data else "GET")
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


def _fl(filters):
    """extend dict -> filter_params 字符串（只保留有效值）"""
    out = []
    for k, v in (filters or {}).items():
        if v is None or v == "" or str(v) == "-1":
            continue
        out.append("%s=%s" % (k, v))
    return "&".join(out)


class Spider(SpiderBase):
    def init(self, extend=""):
        self._ctx = {}

    def homeContent(self, filter=False):
        result = {"class": CATEGORIES}
        if filter:
            result["filters"] = {c["type_id"]: [
                {"key": "sort", "name": "排序", "value": SORT},
                {"key": "itype", "name": "类型", "value": ITYPE},
                {"key": "iarea", "name": "地区", "value": IAREA},
                {"key": "iyear", "name": "年份", "value": IYEAR},
                {"key": "ipay", "name": "资费", "value": IPAY},
            ] for c in CATEGORIES}
        return result

    def homeVideoContent(self):
        return {"list": self._category("tv", "1", {})}

    def _category(self, ch, pg, filters):
        cid = CH.get(ch, CH["tv"])
        fp = _fl(filters)
        body = {
            "action_params": {"query": {"page_id": "channel_list", "channel_id": cid,
                                        "filter_value": "", "filter_params": ""}},
            "page_params": {"page_type": "operation", "page_id": "channel_list",
                            "channel_id": cid, "filter_params": fp},
            "is_new_mark_label": "0", "device_info": {},
        }
        # 翻页带 page_context（官方源做法）
        if int(pg or "1") > 1 and self._ctx.get(ch):
            body["page_context"] = self._ctx[ch]
        j = _j(_http(PAGE_API, body=body)) or {}
        data = j.get("data") or {}
        self._ctx[ch] = data.get("page_context") or None
        cards = ((data.get("modules") or {}).get("normal") or {}).get("cards") or []
        out = []
        for c in cards:
            cl = (c.get("children_list") or {}).get("poster_card") or {}
            for it in (cl.get("cards") or []):
                p = it.get("params") or {}
                if not p.get("cid"):
                    continue
                pic = _pic(p.get("new_pic_vt") or p.get("new_pic_hz") or "")
                out.append({
                    "vod_id": str(p.get("cid")),
                    "vod_name": p.get("title") or "",
                    "vod_pic": pic,
                    "vod_remarks": ("%s %s" % (p.get("year") or "", p.get("main_genre") or "")).strip(),
                })
        return out

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        return {"list": self._category(tid, str(pg), extend or {})}

    def detailContent(self, ids):
        cid = str(ids[0]).split("$")[-1] if ids else ""
        j = _j(_http(VINFO_API + cid)) or {}
        c = j.get("c") or {}
        name = c.get("title") or ""
        vids = c.get("video_ids") or []
        typ = j.get("typ") or []
        nam = j.get("nam") or []
        try:
            actor = ",".join([x for x in (nam[0] if nam and isinstance(nam[0], list) else [])])
        except Exception:
            actor = ""
        try:
            type_name = ",".join([x for x in typ if isinstance(x, str)])
        except Exception:
            type_name = ""

        # 逐批取剧集标题（union idlist，每批 30）
        items = []
        for i in range(0, len(vids), 30):
            batch = vids[i:i + 30]
            txt = _http(UNION_API + ",".join(batch))
            m = re.search(r"QZOutputJson\s*=\s*(\{.*\})", txt, re.S)
            uj = _j(m.group(1)) if m else _j(txt)
            for r in ((uj or {}).get("results") or []):
                f = r.get("fields") or {}
                vid = f.get("vid") or ""
                if not vid:
                    continue
                title = f.get("title") or ""
                cat = f.get("category_map") or []
                catname = ""
                if len(cat) > 1 and isinstance(cat[1], str):
                    catname = cat[1]
                items.append({
                    "title": title, "cat": catname,
                    "url": "https://v.qq.com/x/cover/%s/%s.html" % (cid, vid),
                    "pic": (f.get("pic160x90") or "").replace("/160", ""),
                })
        if not vids:
            items = [{"title": "正片播放", "cat": "", "url": "https://v.qq.com/x/cover/%s.html" % cid, "pic": ""}]

        # 分组：正片 / 预告花絮（按官方源规则）
        zp = [x for x in items if not any(k in x["cat"] for k in _YG)]
        yg = [x for x in items if any(k in x["cat"] for k in _YG)]
        groups, plays = [], []
        if zp:
            groups.append("腾讯视频")
            plays.append("#".join("%s$%s" % (x["title"], x["url"]) for x in zp))
        if yg:
            sub = {
                "预告": [x for x in yg if "预告" in x["cat"]],
                "花絮片花": [x for x in yg if ("花絮" in x["cat"] or "片花" in x["cat"])],
                "特辑": [x for x in yg if ("特辑" in x["cat"] or "幕后" in x["cat"])],
            }
            for gname, arr in sub.items():
                if arr:
                    groups.append(gname)
                    plays.append("#".join("%s$%s" % (x["title"], x["url"]) for x in arr))
        return {"list": [{
            "vod_id": cid, "vod_name": name,
            "vod_pic": _pic(c.get("pic") or ""),
            "vod_content": c.get("description") or "",
            "vod_year": c.get("year") or "",
            "vod_actor": actor, "type_name": type_name,
            "vod_remarks": j.get("rec") or "",
            "vod_play_from": "$$$".join(groups) or "腾讯视频",
            "vod_play_url": "$$$".join(plays) or ("正片播放$https://v.qq.com/x/cover/%s.html" % cid),
        }]}

    def searchContent(self, key, quick=False, pg="1"):
        body = {
            "version": "25042201", "clientType": 1, "filterValue": "",
            "uuid": "B1E50847-D25F-4C4B-BBA0-36F0093487F6", "retry": 0,
            "query": key, "pagenum": max(0, int(pg or "1") - 1), "isPrefetch": True,
            "pagesize": 30, "queryFrom": 0, "searchDatakey": "", "transInfo": "",
            "isneedQc": True, "preQid": "", "adClientInfo": "",
            "extraInfo": {"isNewMarkLabel": "1", "multi_terminal_pc": "1",
                          "themeType": "1", "sugRelatedIds": "{}", "appVersion": ""},
        }
        hdr = {"User-Agent": UA, "Content-Type": "application/json",
               "Origin": "https://v.qq.com", "Referer": REFERER}
        try:
            req = _uq.Request(SEARCH_API, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                              headers=hdr, method="POST")
            r = _uq.urlopen(req, timeout=15)
            raw = r.read()
            if "gzip" in (r.headers.get("Content-Encoding") or "").lower():
                import gzip
                raw = gzip.decompress(raw)
            j = json.loads(raw.decode("utf-8", "ignore"))
        except Exception:
            return {"list": []}
        bad = ("：", "#", "特辑", "“", "剪辑", "片花", "独家", "专访", "纯享", "制作", "幕后",
               "宣传", "MV", "主题曲", "插曲", "彩蛋", "精彩", "集锦", "盘点", "回顾", "解说", "评测")
        seen, out = set(), []
        data = j.get("data") or {}

        def proc(items):
            for it in (items or []):
                vi = it.get("videoInfo") or {}
                doc = it.get("doc") or {}
                title = vi.get("title") or ""
                if not doc.get("id") or not title:
                    continue
                if "<em>" in title or any(k in title for k in bad):
                    continue
                sites = vi.get("playSites") or []
                if sites and not any((s.get("enName") or "").lower() == "qq" for s in sites):
                    continue
                if not (vi.get("episodeSites") or []):
                    continue
                if doc["id"] in seen:
                    continue
                seen.add(doc["id"])
                out.append({
                    "vod_id": str(doc["id"]), "vod_name": re.sub(r"</?em>", "", title),
                    "vod_pic": _pic(vi.get("imgUrl") or ""),
                    "vod_remarks": re.sub(r"</?em>", "", vi.get("subTitle") or ""),
                })

        proc((data.get("normalList") or {}).get("itemList"))
        for box in (data.get("areaBoxList") or []):
            proc(box.get("itemList"))
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None):
        # 播放页 URL 交给盒子解析（官方源 play_parse:true）
        if not str(id).startswith("http"):
            id = "https://v.qq.com/x/cover/%s.html" % id
        return {"parse": 1, "play": id, "url": id, "header": {"User-Agent": UA, "Referer": REFERER}}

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
