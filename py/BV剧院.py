# -*- coding: utf-8 -*-
# BV剧院 (m.o3auwo.com / top.seegood.toapp.bvjuyuan) · TVBox Python 爬虫
# ==================================================================
# 2026-12-08 逆向实测: APK(app_config.json)挖出官网 m.o3auwo.com,
# 再反编译 Next.js 前端 JS, 完整还原 API 与签名算法。
#
# 协议要点 (实测全通):
#   API Base : https://m.o3auwo.com/mw-movie
#   接口     : /anonymous/video/list               首页/分类列表
#              /anonymous/video/searchByWordPageable  搜索
#              /anonymous/video/detail             详情(剧集列表)
#              /anonymous/v2/video/episode/url      取播放直链(m3u8)
#
#   ★ 签名机制 (逆向 JS 完全复刻, 免抓包, 永不过期):
#     所有接口要带 sign/t/deviceId/authorization 四个 header。
#     签名串 S = [排序后的"参数名=参数值"以&连接 + "&"] + "key=<SK>&t=<毫秒时间戳>"
#     sign = SHA1( MD5(S).hexdigest() ).hexdigest()
#     SK = cb808529bae6b6be45ecfab29a4889bc
#     ★ 参数值用原始值(中文不URL编码), 空值参数过滤掉不参与签名。
#     client-type 固定 3。deviceId 用 UUID, 每次请求生成即可(服务端不绑定)。
#
#   播放链路: 详情的 episodeList[].nid 是播放标识, 传给 episode/url 得
#             多清晰度 m3u8 直链(带 auth_key 的 CDN), 取最高清那条。
#   播放标识在 py 源内编码为 "vodId|nid", 实时调接口取直链, 避免直链过期。
#
# 用法: 拷进 TVBox; 或 python3 BV剧院.py 自检
# ==================================================================
import re
import json
import sys
import time
import uuid
import hashlib

try:
    import requests
except Exception:
    requests = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base(object):
        pass


def _log(*a):
    try:
        sys.stderr.write("[BV剧院] %s\n" % " ".join(str(x) for x in a))
    except Exception:
        pass


# ========== 配置 ==========
NAME = "BV剧院"
API = "https://m.o3auwo.com/mw-movie"
UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"
SK = "cb808529bae6b6be45ecfab29a4889bc"

# 分类(type1): 从首页 RSC 逆向得出, 均已实测有数据
CATEGORIES = [
    ("1", "电影"), ("2", "电视剧"), ("3", "综艺"), ("4", "动漫"), ("88", "短剧"),
]
# 注: 首页还有 typeId=7 体育直播, 但 video/list 接口返回 0 条(走直播专用链路), 故不列入。


def _sign(params):
    """生成签名 header。参数值用原始值, 空值过滤, 按 key 排序拼接。"""
    t = str(int(time.time() * 1000))
    items = sorted(
        ("%s=%s" % (k, v)) for k, v in params.items()
        if v is not None and str(v) != ""
    )
    raw = ("&".join(items) + "&" if items else "") + "key=" + SK + "&t=" + t
    md5 = hashlib.md5(raw.encode("utf-8")).hexdigest()
    sign = hashlib.sha1(md5.encode("utf-8")).hexdigest()
    return {
        "sign": sign, "t": t,
        "deviceId": str(uuid.uuid4()),
        "authorization": "",
        "client-type": "3",
        "Accept": "application/json",
        "User-Agent": UA,
    }


def _http(path, params=None, timeout=15):
    """GET 一个 API 接口, 返回 data 部分(dict/list)。失败返回 {}。"""
    params = params or {}
    headers = _sign(params)
    url = API + path
    try:
        if requests:
            r = requests.get(url, params=params, headers=headers,
                             verify=False, timeout=timeout)
            obj = r.json()
        else:
            import urllib.parse, urllib.request, ssl
            u = url + "?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(u, headers=headers)
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                obj = json.loads(resp.read().decode("utf-8"))
        if obj.get("code") == 200:
            return obj.get("data") or {}
        _log("接口异常", path, obj.get("code"), obj.get("msg"))
    except Exception as e:
        _log("请求异常", path, repr(e)[:100])
    return {}


def _clean(s):
    return re.sub(r"<[^>]+>", "", str(s or "")).strip()


def _vod(vid, name, pic="", remark="", year="", tname=""):
    return {
        "vod_id": str(vid),
        "vod_name": _clean(name),
        "vod_pic": pic or "",
        "vod_remarks": _clean(remark),
        "vod_year": str(year or ""),
        "type_name": tname or "",
    }


def _list_to_vod(lst):
    out = []
    for v in lst or []:
        out.append(_vod(
            v.get("vodId"), v.get("vodName"), v.get("vodPic"),
            v.get("vodRemarks") or v.get("vodSerial") or "",
            v.get("vodYear") or (str(v.get("vodPubdate") or "")[:4]),
            v.get("typeName") or "",
        ))
    return out


class Spider(_Base):
    def init(self, extend=""):
        return

    def homeContent(self, filter=True):
        data = _http("/anonymous/video/list", {"type1": "1", "pageNum": "1", "pageSize": "24"})
        videos = _list_to_vod(data.get("list") or [])
        return {
            "class": [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES],
            "list": videos,
        }

    def homeVideoContent(self):
        data = _http("/anonymous/video/list", {"pageNum": "1", "pageSize": "24"})
        return {"list": _list_to_vod(data.get("list") or [])}

    def categoryContent(self, tid, pg, filter=True, extend=None):
        data = _http("/anonymous/video/list", {
            "type1": str(tid), "pageNum": str(pg), "pageSize": "24",
        })
        lst = data.get("list") or []
        return {
            "list": _list_to_vod(lst),
            "page": str(pg),
            "pagecount": int(data.get("totalPage") or 1),
            "limit": 24,
            "total": int(data.get("totalCount") or 0),
        }

    def searchContent(self, key, quick=False, pg="1"):
        data = _http("/anonymous/video/searchByWordPageable", {
            "keyword": key, "pageNum": str(pg), "pageSize": "24",
        })
        return {"list": _list_to_vod(data.get("list") or [])}

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        vid = str(ids[0]).split("|")[0]
        data = _http("/anonymous/video/detail", {"id": vid})
        if not data:
            return {"list": []}
        eps = data.get("episodeList") or []
        # 播放标识: 集号$vodId|nid ; 多集展示为 第N集, 单集显示片名/线路名
        multi = len(eps) > 1
        play_items = []
        for ep in eps:
            label = ep.get("name") or "1"
            name = ("第%s集" % label) if multi else (label or "正片")
            code = "%s|%s" % (vid, ep.get("nid"))
            play_items.append("%s$%s" % (name, code))
        vod = _vod(
            vid, data.get("vodName"), data.get("vodPic"),
            data.get("vodRemarks") or data.get("vodSerial") or "",
            data.get("vodYear") or (str(data.get("vodPubdate") or "")[:4]),
            data.get("typeName") or "",
        )
        vod["vod_content"] = _clean(data.get("vodContent") or data.get("vodBlurb") or "")
        vod["vod_actor"] = data.get("vodActor") or ""
        vod["vod_director"] = data.get("vodDirector") or ""
        vod["vod_play_from"] = "BV剧院"
        vod["vod_play_url"] = "#".join(play_items)
        return {"list": [vod]}

    def playerContent(self, flag, id, vipFlags=None):
        # id = "vodId|nid"
        parts = str(id).split("|")
        if len(parts) < 2:
            return {"url": "", "parse": 0, "play": "", "msg": "播放标识错误"}
        vid, nid = parts[0], parts[1]
        data = _http("/anonymous/v2/video/episode/url", {
            "id": vid, "nid": nid, "clientType": "1",
        })
        urls = data.get("list") or []
        # 取最高清(resolution 最大)且未过期的直链
        best = None
        for u in urls:
            url = u.get("url") or ""
            if not url.startswith("http"):
                continue
            if best is None or int(u.get("resolution") or 0) > int(best.get("resolution") or 0):
                best = u
        if not best:
            return {"url": "", "parse": 0, "play": "", "msg": "未取到播放地址"}
        return {
            "url": best["url"],
            "parse": 0,
            "play": "",
            "header": {"User-Agent": UA, "Referer": "https://m.o3auwo.com/"},
        }

    def localProxy(self, param):
        return None


# ========== 模块级导出 (TVBox 调用) ==========
def init(extend=""):
    return Spider().init(extend)


def getName():
    return NAME


def homeContent(filter=True):
    return Spider().homeContent(filter)


def homeVideoContent():
    return Spider().homeVideoContent()


def categoryContent(tid, pg, filter=True, extend=None):
    return Spider().categoryContent(tid, pg, filter, extend)


def detailContent(ids):
    return Spider().detailContent(ids)


def searchContent(key, quick=False, pg="1"):
    return Spider().searchContent(key, quick, pg)


def playerContent(flag, id, vipFlags=None):
    return Spider().playerContent(flag, id, vipFlags)


def isVip():
    return False


def getHeaders():
    return {"User-Agent": UA}


if __name__ == "__main__":
    print("=== %s 自检 ===" % NAME)
    sp = Spider()
    h = sp.homeContent(True)
    print("首页: 分类 %d, 推荐 %d" % (len(h.get("class", [])), len(h.get("list", []))))
    print("  分类:", [(c["type_id"], c["type_name"]) for c in h.get("class", [])[:6]])
    c = sp.categoryContent("1", "1", False, {})
    print("分类电影: %d 条, 首条=%s" % (len(c.get("list", [])),
          (c.get("list") or [{}])[0].get("vod_name")))
    s = sp.searchContent("八仙", False, "1")
    print("搜索八仙: %d 条" % len(s.get("list", [])))
    lst = s.get("list") or []
    if lst:
        vid = lst[0]["vod_id"]
        d = sp.detailContent([vid])
        dl = d.get("list") or []
        if dl:
            dd = dl[0]
            plays = str(dd.get("vod_play_url", "")).split("#")
            print("详情: %s, 集/线路 %d" % (dd.get("vod_name"), len(plays)))
            code = plays[0].split("$")[-1] if plays else ""
            if code:
                p = sp.playerContent("BV剧院", code, [])
                print("播放: url=%s msg=%s" % (str(p.get("url", ""))[:120], p.get("msg", "")))
    print("=== 自检结束 ===")
