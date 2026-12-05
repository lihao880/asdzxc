# -*- coding: utf-8 -*-
# 优酷视频 —— TVBox / FongMi 单文件 py 源
# 来源：EasyTVbox(EasyXC) drpy2 lib/优酷.js 转写（2026-12-04）
# 逻辑（官方公开接口，沙箱实测可用）：
#   分类  https://www.youku.com/category/data?optionRefresh=1&pageNo=N&params={筛选JSON}
#   搜索  https://search.youku.com/api/search?pg=N&keyword=xxx
#   详情  https://search.youku.com/api/search?appScene=show_episode&showIds=xxx
#   播放  v.youku.com 播放页 URL 交给盒子解析接口（parse=1）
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
REFERER = "https://www.youku.com/"
CAT_API = "https://www.youku.com/category/data"
SEARCH_API = "https://search.youku.com/api/search"
DETAIL_API = "https://search.youku.com/api/search?appScene=show_episode&showIds="

CATEGORIES = [{"type_id": n, "type_name": n} for n in
              ["电视剧", "电影", "综艺", "动漫", "少儿", "纪录片", "文化", "亲子", "教育", "搞笑", "生活", "体育", "音乐", "游戏"]]


def _http(url, timeout=15, retries=2):
    hdr = {"User-Agent": UA, "Referer": REFERER}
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


def _vid_from_link(link):
    m = re.search(r"id_([^.&?]+)", link or "")
    return m.group(1) if m else ""


class Spider(SpiderBase):
    def init(self, extend=""):
        self._sessions = {}

    def homeContent(self, filter=False):
        result = {"class": CATEGORIES}
        if filter:
            result["filters"] = {c["type_id"]: [] for c in CATEGORIES}
        return result

    def homeVideoContent(self):
        return {"list": self._category("电视剧", "1", {})}

    def _category(self, cate, pg, fl):
        params = dict(fl or {})
        params["type"] = cate
        pstr = urllib.parse.quote(json.dumps(params, ensure_ascii=False, separators=(",", ":")))
        url = "%s?optionRefresh=1&pageNo=%s&params=%s" % (CAT_API, pg, pstr)
        # 翻页带 session（官方源机制）
        if int(pg or "1") > 1 and self._sessions.get(cate):
            url = url.replace("optionRefresh=1", "session=" + urllib.parse.quote(self._sessions[cate]))
        j = _j(_http(url)) or {}
        fd = ((j.get("data") or {}).get("filterData") or {})
        sess = fd.get("session")
        if sess:
            self._sessions[cate] = json.dumps(sess, ensure_ascii=False, separators=(",", ":"))
        out = []
        for it in (fd.get("listData") or []):
            link = it.get("videoLink") or ""
            vid = _vid_from_link(link)
            if not vid:
                vid = "msearch:"  # 官方源降级
            out.append({
                "vod_id": vid,
                "vod_name": it.get("title") or "",
                "vod_pic": _pic(it.get("img") or ""),
                "vod_remarks": it.get("subTitle") or it.get("summary") or "",
            })
        return out

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        return {"list": self._category(tid, str(pg), extend or {})}

    def detailContent(self, ids):
        vid = str(ids[0]) if ids else ""
        j = _j(_http(DETAIL_API + vid)) or {}
        plays = j.get("serisesList") or []
        name = j.get("sourceName") or ""
        out = []
        names = [(it.get("title") or "") for it in plays]
        # 若所有剧集标题相同（跨平台源常见），改用 displayName/序号区分
        same_title = len(plays) > 1 and len(set(names)) == 1
        for idx, it in enumerate(plays):
            vurl = it.get("url")
            if not vurl:
                vurl = "https://v.youku.com/v_show/id_%s.html" % (it.get("videoId") or "")
            # 没有可播 URL 的条目跳过（跨平台源视频页无 id 也无 url 时才是真无效）
            if not vurl or vurl.endswith("id_.html"):
                continue
            title = (it.get("displayName") or it.get("title") or "")
            if same_title or not title or title in names[0]:
                title = "第%d集" % (idx + 1)
            desc = it.get("showVideoStage") or it.get("title") or ""
            out.append({"title": title, "url": vurl, "desc": desc, "pic": it.get("thumbUrl") or ""})
        play_url = "#".join("%s$%s" % (x["title"], x["url"]) for x in out if x["url"])
        return {"list": [{
            "vod_id": vid, "vod_name": name,
            "vod_remarks": name,
            "vod_play_from": "优酷", "vod_play_url": play_url,
        }]}

    def searchContent(self, key, quick=False, pg="1"):
        url = "%s?pg=%s&keyword=%s" % (SEARCH_API, pg, urllib.parse.quote(key))
        j = _j(_http(url)) or {}
        out = []
        for it in (j.get("pageComponentList") or []):
            cd = it.get("commonData")
            if not cd or not cd.get("titleDTO"):
                continue
            sid = cd.get("showId")
            # 部分 showId 含 UTF-8 替换字符(efbfbd)，是坏数据，跳过
            if not sid or "efbfbd" in sid.lower() or "\ufffd" in sid:
                continue
            out.append({
                "vod_id": sid,
                "vod_name": cd["titleDTO"].get("displayName") or "",
                "vod_pic": _pic(((cd.get("posterDTO") or {}).get("vThumbUrl")) or ""),
                "vod_remarks": (cd.get("updateNotice") or "") + " " + (cd.get("feature") or ""),
            })
        return {"list": out}

    def playerContent(self, flag, id, vipFlags=None):
        # 详情页 url 已是播放页；parse=1 交给盒子解析
        url = str(id)
        if not url.startswith("http"):
            url = "https://v.youku.com/v_show/id_%s.html" % url
        return {"parse": 1, "play": url, "url": url, "header": {"User-Agent": UA, "Referer": REFERER}}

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
