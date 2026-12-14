# -*- coding: utf-8 -*-
"""自媒体平台注册表（10 个平台）。

字段说明：
  id / name     平台标识与展示名
  method        检测主通道：
                  sogou_wechat   搜狗微信搜索三段式（Playwright 真实 Chrome）
                  baidu_site     百度 site: 域名 检索（urllib）
                  weibo_api      微博 m站开放接口
                  bilibili_api   B站 web 搜索接口
                  wb_insite      webbridge 真实浏览器站内直搜（v1.1，登录态内准确率最高）
                  none           无公开网页通道（如实标注，建议 APP 内人工复查）
  fallback      降级通道（主通道失败时启用）
  domains       site: 检索用的域名
  note          渠道能力说明（写入报告，含局限）
"""

SOCIAL_PLATFORMS = [
    {"id": "wechat_mp", "name": "微信公众号", "domains": ["mp.weixin.qq.com"],
     "method": "sogou_wechat", "fallback": "baidu_site",
     "note": "搜狗微信主通道 + 百度 site:mp.weixin.qq.com 补链；公开索引仅覆盖近约6个月，更早文章需公众号后台"},
    {"id": "weibo", "name": "微博", "domains": ["weibo.com", "m.weibo.cn"],
     "method": "weibo_api", "fallback": "baidu_site",
     "note": "m.weibo.cn 开放容器接口可取博文与互动数"},
    {"id": "douyin", "name": "抖音", "domains": ["douyin.com", "v.douyin.com"],
     "method": "wb_insite", "fallback": "baidu_site",
     "note": "webbridge 站内直搜优先（登录态内视频卡片），降级百度 site: 侧写；视频本身建议 APP 内人工复核"},
    {"id": "xiaohongshu", "name": "小红书", "domains": ["xiaohongshu.com", "xhslink.com"],
     "method": "wb_insite", "fallback": "baidu_site",
     "note": "webbridge 站内直搜优先（登录态内笔记卡片），降级百度 site: 侧写"},
    {"id": "kuaishou", "name": "快手", "domains": ["kuaishou.com", "video.kuaishou.com"],
     "method": "wb_insite", "fallback": "baidu_site",
     "note": "webbridge 站内直搜优先（网页端结果较稀疏如实标注），降级百度 site: 侧写"},
    {"id": "bilibili", "name": "B站", "domains": ["bilibili.com", "b23.tv"],
     "method": "bilibili_api", "fallback": "baidu_site",
     "note": "web 搜索接口可取视频/专栏结果与播放量"},
    {"id": "zhihu", "name": "知乎", "domains": ["zhihu.com", "zhuanlan.zhihu.com"],
     "method": "wb_insite", "fallback": "baidu_site",
     "note": "webbridge 站内直搜优先（登录墙较严，有登录态可取回答/文章），降级百度 site: 侧写"},
    {"id": "toutiao", "name": "今日头条", "domains": ["toutiao.com"],
     "method": "wb_insite", "fallback": "baidu_site",
     "note": "webbridge 站内直搜优先（资讯频道条目+来源媒体），降级百度 site: 侧写"},
    {"id": "baijiahao", "name": "百家号", "domains": ["baijiahao.baidu.com"],
     "method": "baidu_site", "fallback": None,
     "note": "百度自有生态，收录通常最好"},
    {"id": "channels", "name": "微信视频号", "domains": [],
     "method": "none", "fallback": None,
     "note": "无公开网页搜索通道（腾讯未开放），本 skill 如实标注『无公开检测通道』，建议在微信 APP 内人工搜索复核"},
]


def get_platform(pid):
    """查平台（v1.4：含用户自定义；已停用渠道视为不存在）。"""
    import user_channels
    return user_channels.find("social", pid)
