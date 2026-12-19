# GFWList → Bowel 规则集转换报告

- **来源**: `https://raw.githubusercontent.com/gfwlist/gfwlist/master/gfwlist.txt`
- **上游 Last Modified**: `Fri, 18 Dec 2026 13:58:24 +0000`
- **上游 Checksum**: `/8bUZ3+GzToPsCPXQbbmgg`
- **原始总行数**: 4588
- **输出 `gfwlist.yaml`（`behavior: domain`）**: **4393** 条
- **输出 `gfwlist-whitelist.yaml`（`behavior: domain`）**: **31** 条
- **输出 `gfwlist-classical.yaml`（`behavior: classical`）**: **4402** 条（含 7 条 `DOMAIN-WILDCARD`、1 条 `IP-CIDR`、1 条 `DOMAIN-REGEX`）

## 处理明细

- 重复域名去重: 4
- 冗余子域折叠: 19（`chenshan20042005.wordpress.com`, `chinaview.wordpress.com`, `cnbbnews.wordpress.com`, `freedominfonetweb.wordpress.com`, `hka8964.wordpress.com`, `hkanews.wordpress.com`, `hqsbnet.wordpress.com`, `hqsbonline.wordpress.com`, `ifreechina.wordpress.com`, `investigating.wordpress.com`, `jobnewera.wordpress.com`, `matthewdgreen.wordpress.com`, `minghuiyw.wordpress.com`, `quote.longbridge.global`, `sujiatun.wordpress.com`, `wo3ttt.wordpress.com`, `www.hustlercash.com`, `www.kindleren.com`, `xijie.wordpress.com`）
- 转为 `+.domain` 的纯前缀通配符: 4
- 转为 `+.domain` 的路径规则宿主: 0
- `exclude.txt` 排除: 0
- 保留在代理列表中的 `.cn` 域名: 15（`666pool.cn`, `bloomberg.cn`, `daxa.cn`, `futu.cn`, `futubull.cn`, `lightnovel.cn`, `longportapp.cn`, `openapi-quote.longbridge.cn`, `openapi-trade.longbridge.cn`, `openapi.longbridge.cn`, `schwab.com.cn`, `tigerbbs.cn`, `uupool.cn`, `zhijianfengyi.cn`, `zmw.cn`）

## `domain` 模式未纳入的条目

- 单标签规则（3）: `||goog`, `||gle`, `||google`
- IP 规则（1，仅 `classical` 模式包含）: `85.17.73.31/32`
- 正则规则（1）: `/^https?:\/\/[^\/]+blogspot\.(.*)/`
- 路径规则（10）: `|http://www.dmm.com/netgame`, `|http://viu.tv/ch/`, `|http://viu.tv/encore/`, `|http://akademiye.org/ug`, `|http://busu.org/news`, `|http://e-zone.com.hk/discuz`, `|http://old.honeynet.org/scans/scan31/sub/doug_eric/spam_translation.html`, `|http://www.skype.com/intl/`, `|http://www.skype.com/zh-Hant`, `|https://w3s.link/ipfs`
- 局部通配符（7，仅 `classical` 模式包含）: `||cdn*.i-scmp.com`, `|http://cdn*.search.xxx/`, `|https://fbcdn*.akamaihd.net/`, `||boxun*.azurewebsites.net`, `|http://*2.bahamut.com.tw`, `|https://ss*.4sqi.net`, `||img*.picturedip.com`
- 通配符+路径（3）: `||addons.mozilla.org/*-*/firefox/addon/ublock-origin/*`, `||addons.mozilla.org/firefox/downloads/file/*/ublock_origin-*.xpi`, `|http://hum*.uchicago.edu/faculty/ywang/history`
- 其他白名单例外（1）: `@@/^https?:\/\/(?=.*?(2x3|ni5|j5o))[a-z0-9.-]+\.xn--ngstr-lra8j\.com$`
- 其他无法解析（0）: 无
