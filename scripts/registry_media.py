# -*- coding: utf-8 -*-
"""权威媒体注册表：全国性权威媒体（Tier1，15 家）+ 垂直财经媒体（Tier2，52 家，
v1.5 补录财经网；v1.6 补全 30 家：证券/期货专业报、综合财经报纸周刊、财经门户、
港股资讯、科创财经新媒体）+ 地区主流媒体（Tier3，v1.3 新增，经济重点省市精选，--regions 按需启用）。

字段说明：
  name        媒体名称（报告中展示）
  domains     官网域名列表（site: 检索用，支持多域名覆盖移动站/子站）
  group       tier1=全国权威 / tier2=垂直财经 / tier3=地区主流（由 group_of 判定）
  region      所属省/市（仅 tier3 有，--regions 过滤用）
  site_search 站内搜索 URL 模板（{q}=关键词）；无公开站内搜索的填 None，走 site: 检索
  note        渠道备注（写入报告渠道说明）
"""

TIER1_NATIONAL = [
    {"id": "xinhua", "name": "新华网", "domains": ["xinhuanet.com", "news.cn"], "site_search": None,
     "note": "国家通讯社官网，通稿首发源"},
    {"id": "people", "name": "人民网", "domains": ["people.com.cn"], "site_search": "http://search.people.cn/s/?keyword={q}",
     "note": "人民日报官网"},
    {"id": "cctv", "name": "央视网", "domains": ["cctv.com", "cctv.cn"], "site_search": None,
     "note": "中央广播电视总台官网"},
    {"id": "gmw", "name": "光明网", "domains": ["gmw.cn"], "site_search": "https://so.gmw.cn/searchnews?keyword={q}",
     "note": "光明日报官网"},
    {"id": "chinanews", "name": "中国新闻网", "domains": ["chinanews.com.cn", "chinanews.com"], "site_search": None,
     "note": "中新社官网"},
    {"id": "bjnews", "name": "新京报", "domains": ["bjnews.com.cn", "bjd.com.cn"], "site_search": None,
     "note": "新京报/北京日报报业集团"},
    {"id": "ycwb", "name": "羊城晚报", "domains": ["ycwb.com"], "site_search": None,
     "note": "羊城晚报报业集团"},
    {"id": "thepaper", "name": "澎湃新闻", "domains": ["thepaper.cn"], "site_search": "https://www.thepaper.cn/searchResult.jsp?inpSearch={q}",
     "note": "上海报业集团旗下新型主流媒体"},
    {"id": "ce", "name": "经济日报", "domains": ["ce.cn", "paper.ce.cn"], "site_search": None,
     "note": "经济日报/中国经济网"},
    {"id": "cyol", "name": "中国青年报", "domains": ["cyol.com"], "site_search": None,
     "note": "中国青年报社"},
    {"id": "huanqiu", "name": "环球网", "domains": ["huanqiu.com"], "site_search": "https://search.huanqiu.com/?keyword={q}",
     "note": "环球时报官网"},
    {"id": "grrb", "name": "工人日报", "domains": ["grrb.com.cn", "workercn.cn"], "site_search": None,
     "note": "工人日报社"},
    {"id": "legaldaily", "name": "法治日报", "domains": ["legaldaily.com.cn"], "site_search": None,
     "note": "法治日报社（政法类权威）"},
    {"id": "stdaily", "name": "科技日报", "domains": ["stdaily.com"], "site_search": None,
     "note": "科技日报社（科技类权威）"},
    {"id": "farmersdaily", "name": "农民日报", "domains": ["farmersdaily.com.cn"], "site_search": None,
     "note": "农民日报社（三农类权威）"},
]

TIER2_FINANCE = [
    {"id": "cnstock", "name": "上海证券报", "domains": ["cnstock.com"], "site_search": None,
     "note": "新华社旗下，证监会指定信披媒体"},
    {"id": "cs", "name": "中国证券报", "domains": ["cs.com.cn"], "site_search": "https://cs.com.cn/search?keyword={q}",
     "note": "新华社旗下，中证网"},
    {"id": "chinafund", "name": "中国基金报", "domains": ["chinafund.cn", "cnfund.cn"], "site_search": None,
     "note": "基金行业头部媒体"},
    {"id": "stcn", "name": "证券时报", "domains": ["stcn.com"], "site_search": None,
     "note": "人民日报社旗下"},
    {"id": "zqrb", "name": "证券日报", "domains": ["zqrb.cn"], "site_search": None,
     "note": "经济日报社旗下"},
    {"id": "jj21", "name": "21世纪经济报道", "domains": ["21jingji.com"], "site_search": None,
     "note": "南方财经全媒体集团"},
    {"id": "yicai", "name": "第一财经", "domains": ["yicai.com"], "site_search": "https://www.yicai.com/search?keywords={q}",
     "note": "上海广播电视台旗下"},
    {"id": "nbd", "name": "每日经济新闻", "domains": ["nbd.com.cn"], "site_search": "https://so.nbd.com.cn/search?keyword={q}",
     "note": "每经，财经大报"},
    {"id": "caixin", "name": "财新", "domains": ["caixin.com"], "site_search": "https://search.caixin.com/new/search?keyword={q}",
     "note": "财新传媒（部分内容付费墙）"},
    {"id": "caijing", "name": "财经网", "domains": ["caijing.com.cn"], "site_search": None,
     "note": "《财经》杂志官网（v1.5 补录；此前不在名单导致永检不出）"},
    {"id": "jiemian", "name": "界面新闻", "domains": ["jiemian.com"], "site_search": "https://www.jiemian.com/search/?keywords={q}",
     "note": "上海报业集团"},
    {"id": "eeo", "name": "经济观察报", "domains": ["eeo.com.cn"], "site_search": None,
     "note": "经济观察研究院"},
    {"id": "ftchinese_gov", "name": "金融时报(中国)", "domains": ["financialnews.com.cn"], "site_search": None,
     "note": "中国人民银行主管"},
    {"id": "cls", "name": "财联社", "domains": ["cls.cn"], "site_search": "https://www.cls.cn/searchPage?keyword={q}&type=telegram",
     "note": "电报式快讯头部"},
    {"id": "sina_fin", "name": "新浪财经", "domains": ["finance.sina.com.cn"], "site_search": "https://search.sina.com.cn/?q={q}&c=news&from=channel",
     "note": "门户财经"},
    {"id": "qq_news", "name": "腾讯新闻/腾讯财经", "domains": ["new.qq.com", "news.qq.com"], "site_search": None,
     "note": "门户财经"},
    {"id": "netease_fin", "name": "网易财经/网易号", "domains": ["money.163.com", "163.com"], "site_search": None,
     "note": "门户财经+网易号分发"},
    {"id": "ifeng_fin", "name": "凤凰财经", "domains": ["finance.ifeng.com", "ifeng.com"], "site_search": None,
     "note": "门户财经"},
    {"id": "eastmoney", "name": "东方财富", "domains": ["eastmoney.com", "caifuhao.eastmoney.com"], "site_search": None,
     "note": "流量最大的财经门户+财富号"},
    {"id": "ths", "name": "同花顺", "domains": ["10jqka.com.cn"], "site_search": None,
     "note": "行情平台资讯频道"},
    {"id": "xueqiu", "name": "雪球", "domains": ["xueqiu.com"], "site_search": None,
     "note": "投资者社区"},
    {"id": "wind", "name": "Wind资讯", "domains": [], "site_search": None,
     "note": "万得终端资讯无公开网页版，走『Wind资讯』微信公众号通道（在自媒体层检测）"},
    # ---------------- v1.6 补全：财经媒体名单 30 家（TIER2 22→52） ----------------
    # 证券/期货/金融专业报
    {"id": "jjckb", "name": "经济参考报", "domains": ["jjckb.cn", "jjckb.xinhuanet.com"], "site_search": None,
     "note": "新华社旗下重点财经报纸（v1.6 补录）"},
    {"id": "jrtzb", "name": "金融投资报", "domains": ["jrtzb.cn"], "site_search": None,
     "note": "四川日报报业集团旗下证券专业报（v1.6 补录）"},
    {"id": "qhrb", "name": "期货日报", "domains": ["qhrb.com.cn"], "site_search": None,
     "note": "期货行业权威媒体（v1.6 补录）"},
    {"id": "dzzq", "name": "大众证券报", "domains": ["dzzq.com.cn"], "site_search": None,
     "note": "江苏证券专业报（v1.6 补录）"},
    {"id": "cbimc", "name": "中国银行保险报", "domains": ["cbimc.cn"], "site_search": None,
     "note": "中保网，国家金融监督管理总局主管（v1.6 补录）"},
    {"id": "hongzhoukan", "name": "证券市场红周刊", "domains": ["hongzhoukan.com"], "site_search": None,
     "note": "证券市场周刊旗下（v1.6 补录）"},
    # 综合性财经报纸/周刊
    {"id": "cb", "name": "中国经营报", "domains": ["cb.com.cn"], "site_search": None,
     "note": "中国经营网，中国经营报社（v1.6 补录）"},
    {"id": "chinatimes", "name": "华夏时报", "domains": ["chinatimes.cc"], "site_search": None,
     "note": "华夏时报社（财经周报）（v1.6 补录）"},
    {"id": "ceweekly", "name": "中国经济周刊", "domains": ["ceweekly.cn"], "site_search": None,
     "note": "人民日报社主管（v1.6 补录）"},
    {"id": "cbt", "name": "中华工商时报", "domains": ["cbt.com.cn"], "site_search": None,
     "note": "全国工商联主管（v1.6 补录）"},
    {"id": "bbtnews", "name": "北京商报", "domains": ["bbtnews.com.cn"], "site_search": None,
     "note": "北京日报报业集团旗下财经日报（v1.6 补录）"},
    {"id": "cenn", "name": "中国企业报", "domains": ["cenn.cn"], "site_search": None,
     "note": "中国企业报集团（v1.6 补录）"},
    {"id": "xcf", "name": "新财富", "domains": ["xcf.cn"], "site_search": None,
     "note": "新财富杂志（资本市场研究榜单影响力大）（v1.6 补录）"},
    {"id": "time_weekly", "name": "时代周报/时代财经", "domains": ["time-weekly.com", "timesfinance.com"], "site_search": None,
     "note": "南方出版传媒旗下（v1.6 补录）"},
    # 财经门户/资讯平台
    {"id": "wallstreetcn", "name": "华尔街见闻", "domains": ["wallstreetcn.com"], "site_search": None,
     "note": "全球宏观快讯头部（v1.6 补录）"},
    {"id": "lanjinger", "name": "蓝鲸财经", "domains": ["lanjinger.com"], "site_search": None,
     "note": "上海报业集团旗下财经新媒体（v1.6 补录）"},
    {"id": "jrj", "name": "金融界", "domains": ["jrj.com.cn"], "site_search": None,
     "note": "老牌财经门户（v1.6 补录）"},
    {"id": "hexun", "name": "和讯网", "domains": ["hexun.com"], "site_search": None,
     "note": "老牌财经门户（v1.6 补录）"},
    {"id": "cnfol", "name": "中金在线", "domains": ["cnfol.com"], "site_search": None,
     "note": "财经门户（与中金公司 CICC 无关）（v1.6 补录）"},
    {"id": "stockstar", "name": "证券之星", "domains": ["stockstar.com"], "site_search": None,
     "note": "证券资讯老牌站点（v1.6 补录）"},
    {"id": "p5w", "name": "全景网", "domains": ["p5w.net"], "site_search": None,
     "note": "证监会指定信息披露与路演平台（v1.6 补录）"},
    {"id": "sohu_fin", "name": "搜狐财经", "domains": ["business.sohu.com"], "site_search": None,
     "note": "门户财经（v1.6 补录）"},
    {"id": "ftchinese", "name": "FT中文网", "domains": ["ftchinese.com"], "site_search": None,
     "note": "英国《金融时报》中文站（v1.6 补录）"},
    # 港股/海外资讯
    {"id": "zhitong", "name": "智通财经", "domains": ["zhitongcaijing.com"], "site_search": None,
     "note": "港股资讯头部（v1.6 补录）"},
    {"id": "gelonghui", "name": "格隆汇", "domains": ["gelonghui.com"], "site_search": None,
     "note": "港股/海外投研社区（v1.6 补录）"},
    # 科创财经新媒体（AI 平台引用率高）
    {"id": "kr36", "name": "36氪", "domains": ["36kr.com"], "site_search": None,
     "note": "科创财经新媒体（v1.6 补录）"},
    {"id": "huxiu", "name": "虎嗅", "domains": ["huxiu.com"], "site_search": None,
     "note": "商业科技新媒体（v1.6 补录）"},
    {"id": "tmtpost", "name": "钛媒体", "domains": ["tmtpost.com"], "site_search": None,
     "note": "科技财经新媒体（v1.6 补录）"},
    {"id": "iyiou", "name": "亿欧", "domains": ["iyiou.com"], "site_search": None,
     "note": "产业创新研究媒体（v1.6 补录）"},
    {"id": "pedaily", "name": "投资界", "domains": ["pedaily.cn"], "site_search": None,
     "note": "清科旗下创投媒体（v1.6 补录）"},
]

# v1.3：地区主流媒体（经济重点省市精选；默认不采集，full/schedule --regions 启用）
TIER3_REGIONAL = [
    # 北京
    {"id": "bjrb", "name": "北京日报", "domains": ["bjd.com.cn"], "region": "北京", "site_search": None,
     "note": "北京日报社（北京市委机关报）"},
    {"id": "ynet", "name": "北京青年报", "domains": ["ynet.com"], "region": "北京", "site_search": None,
     "note": "北青网（北京青年报社）"},
    # 上海
    {"id": "jfdaily", "name": "解放日报/上观新闻", "domains": ["jfdaily.com"], "region": "上海", "site_search": None,
     "note": "解放日报社/上观新闻（上海市委机关报）"},
    {"id": "whb", "name": "文汇报", "domains": ["whb.cn"], "region": "上海", "site_search": None,
     "note": "文汇报社"},
    {"id": "xinmin", "name": "新民晚报", "domains": ["xinmin.cn"], "region": "上海", "site_search": None,
     "note": "新民晚报社（新民网）"},
    # 广东
    {"id": "nanfang", "name": "南方日报/南方网", "domains": ["southcn.com"], "region": "广东", "site_search": None,
     "note": "南方报业传媒集团（广东省委机关报）"},
    {"id": "oeeee", "name": "南方都市报", "domains": ["oeeee.com"], "region": "广东", "site_search": None,
     "note": "南都传媒（奥一网）"},
    {"id": "dayoo", "name": "广州日报/大洋网", "domains": ["dayoo.com"], "region": "广东", "site_search": None,
     "note": "广州日报社"},
    {"id": "sznews", "name": "深圳特区报/深圳新闻网", "domains": ["sznews.com"], "region": "广东", "site_search": None,
     "note": "深圳报业集团"},
    # 浙江
    {"id": "zjol", "name": "浙江日报/潮新闻", "domains": ["zjol.com.cn"], "region": "浙江", "site_search": None,
     "note": "浙江日报报业集团（浙江在线）"},
    {"id": "qjwb", "name": "钱江晚报", "domains": ["qjwb.com.cn"], "region": "浙江", "site_search": None,
     "note": "钱江晚报社（含小时新闻客户端）"},
    {"id": "hzdaily", "name": "都市快报/杭州网", "domains": ["hangzhou.com.cn"], "region": "浙江", "site_search": None,
     "note": "杭州日报报业集团"},
    # 江苏
    {"id": "xhby", "name": "新华日报/交汇点", "domains": ["xhby.net"], "region": "江苏", "site_search": None,
     "note": "新华报业传媒集团（江苏省委机关报）"},
    {"id": "yzwb", "name": "扬子晚报", "domains": ["yzwb.net"], "region": "江苏", "site_search": None,
     "note": "扬子晚报社（含紫牛新闻）"},
    {"id": "jschina", "name": "中国江苏网", "domains": ["jschina.com.cn"], "region": "江苏", "site_search": None,
     "note": "新华报业传媒集团（江苏省重点门户）"},
    # 四川
    {"id": "scol", "name": "四川在线", "domains": ["scol.com.cn"], "region": "四川", "site_search": None,
     "note": "四川日报报业集团（川观新闻同源）"},
    {"id": "thecover", "name": "封面新闻", "domains": ["thecover.cn"], "region": "四川", "site_search": None,
     "note": "四川日报报业集团（封面传媒）"},
    # 湖北
    {"id": "cnhubei", "name": "湖北日报/荆楚网", "domains": ["cnhubei.com"], "region": "湖北", "site_search": None,
     "note": "湖北日报传媒集团（省委机关报）"},
    {"id": "cjn", "name": "长江日报/长江网", "domains": ["cjn.cn"], "region": "湖北", "site_search": None,
     "note": "长江日报报业集团（武汉市委机关报）"},
    # 山东
    {"id": "dzwww", "name": "大众日报/大众网", "domains": ["dzwww.com"], "region": "山东", "site_search": None,
     "note": "大众报业集团（山东省委机关报）"},
    {"id": "qlwb", "name": "齐鲁晚报/齐鲁壹点", "domains": ["qlwb.com.cn"], "region": "山东", "site_search": None,
     "note": "齐鲁晚报社"},
    # 其他经济重点省市（各 1 家主力）
    {"id": "cqnews", "name": "重庆日报/重庆新闻网", "domains": ["cqnews.net"], "region": "重庆", "site_search": None,
     "note": "重庆日报报业集团"},
    {"id": "hsw", "name": "华商报/华商网", "domains": ["hsw.cn"], "region": "陕西", "site_search": None,
     "note": "陕西华商传媒集团"},
    {"id": "voc", "name": "湖南日报/华声在线", "domains": ["voc.com.cn"], "region": "湖南", "site_search": None,
     "note": "湖南日报社（省委机关报）"},
    {"id": "dahe", "name": "大河报/大河网", "domains": ["dahe.cn"], "region": "河南", "site_search": None,
     "note": "大河报社（河南日报报业集团）"},
    {"id": "enorth", "name": "北方网", "domains": ["enorth.com.cn"], "region": "天津", "site_search": None,
     "note": "天津海河传媒中心（天津日报系主力门户）"},
    {"id": "hebnews", "name": "河北日报/河北新闻网", "domains": ["hebnews.cn"], "region": "河北", "site_search": None,
     "note": "河北日报社（省委机关报）"},
]

CORE_MEDIA = TIER1_NATIONAL + TIER2_FINANCE   # 默认采集口径（94 渠道口径中的媒体层 67 家）
ALL_MEDIA = CORE_MEDIA + TIER3_REGIONAL


def group_of(media):
    """判定媒体所属渠道层（v1.3：新增地区层后取代散落的 in 判断；
    v1.4：用户自定义媒体带显式 group 字段，优先尊重）。"""
    g = media.get("group")
    if g in ("tier1", "tier2", "tier3"):
        return g
    if media in TIER1_NATIONAL:
        return "tier1"
    if media in TIER2_FINANCE:
        return "tier2"
    return "tier3"


def regional_pool(regions):
    """按地区筛选地区媒体池（v1.4：含用户自定义 tier3 媒体）。
    regions：'all' → 全部；['北京','广东'] → region 匹配（无 region 字段的自定义媒体仅 all 时纳入）。"""
    import user_channels
    pool = user_channels.effective_tier3()
    if not regions or regions == "all":
        return list(pool)
    wanted = [r.strip() for r in regions if r.strip()]
    return [m for m in pool
            if m.get("region") and any(w in m["region"] or m["region"] in w for w in wanted)]


def get_media(mid):
    import user_channels
    return user_channels.find("media", mid)


def media_by_domain(domain):
    """按 URL 域名反查媒体（判断某条搜索结果属于哪家媒体；v1.4：含用户自定义）。"""
    import user_channels
    for m in user_channels.effective_media():
        for d in m.get("domains", []):
            if domain == d or domain.endswith("." + d):
                return m
    return None
