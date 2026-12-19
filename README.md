# gfwlist-for-bowel

定时从 [gfwlist/gfwlist](https://github.com/gfwlist/gfwlist) 拉取 `gfwlist.txt`（Base64 AutoProxy 格式），转换为 **Bowel / mihomo 可直接导入**的 YAML 规则集，并由 GitHub Actions 自动提交到 `dist/` 目录。

## 输出文件

| 文件 | 格式 / Behavior | 说明 |
| --- | --- | --- |
| `dist/gfwlist.yaml` | `domain` | **推荐直接导入 Bowel**。去重并折叠冗余子域，纯 `+.domain` 列表，0 条跳过、匹配性能最好 |
| `dist/gfwlist-whitelist.yaml` | `domain` | 上游 `@@\|\|...` 白名单例外子域。仅当你把 `default` 改为直连且想保留例外直连时，导入 `direct` 并排在 GFW 组上面 |
| `dist/gfwlist-classical.yaml` | `classical` | 额外包含局部通配符（`DOMAIN-WILDCARD`）、纯 IP（`IP-CIDR`）和可安全转换的 `DOMAIN-REGEX`；匹配效率略低于 `domain` |
| `dist/report.md` | Markdown | 每次转换的统计及未纳入 `domain` 列表的条目明细（也会同步输出到 GitHub Actions 的 Job Summary） |

## 部署到 GitHub Actions

1. 在 GitHub 新建一个仓库（例如 `gfwlist-for-bowel`），设为 **Public**（方便 Bowel 直接拉取，也可用 jsDelivr CDN）。
2. 将本目录所有文件（注意包含隐藏目录 `.github/workflows/update.yml`）推送到仓库的 `main` 分支：
   ```bash
   git init -b main
   git add .
   git commit -m "init: gfwlist converter for bowel"
   git remote add origin https://github.com/bohrlux/gfwlist-for-bowel.git
   git push -u origin main
   ```
3. 打开仓库的 **Actions** 页面 → 选择 **Update GFWList for Bowel** → 点击 **Run workflow** 手动执行一次，生成 `dist/` 目录。
   - 之后会每 6 小时自动执行一次（`17 */6 * * *`）。
   - 只有 `dist/*.yaml` 实际变化时才会产生提交，不会刷空提交。

## 导入到 Bowel

任选一条链接粘贴到 Bowel 的「导入规则集」：

- **jsDelivr（国内通常更快，推荐）**：
  ```text
  https://gcore.jsdelivr.net/gh/bohrlux/gfwlist-for-bowel@main/dist/gfwlist.yaml
  ```
- **GitHub Raw（实时性最高，更新无 CDN 缓存延迟）**：
  ```text
  https://raw.githubusercontent.com/bohrlux/gfwlist-for-bowel/main/dist/gfwlist.yaml
  ```

Bowel 会每 **24 小时**自动重新拉取并热重载规则集，更新失败时保留上一份可用列表。

### 路由组放置与 DNS 提醒

1. 建议新建一个路由组（例如 `GFWList`），放到其他代理分组之后、`direct` 之前（不要挂到 `default`，否则会在 `GEOSITE,cn` 之后才执行）。
2. 如需切换为纯 GFWList 模式，再把 `default`（其他流量）改为直连，并按需把 `gfwlist-whitelist.yaml` 导入到比 GFWList 更靠前的 `direct` 组中。
3. **DNS 与出口锁定提醒**：若配置使用 `enhanced-mode: normal` 且默认使用国内 DoH，Bowel 仅会对开启「出口锁定」的分组自动注入 `rule-set:` 远程 DNS 策略；但开启锁定也会让关闭接管后的该组流量被拒绝，如只使用系统代理可保持不锁定。

## 自定义选项

- 编辑 `exclude.txt` 即可排除指定域名及其所有子域（每行一个，`#` 开头为注释）。
- 如需把带路径规则的宿主也纳入域名列表，可在 `.github/workflows/update.yml` 里给 `python convert.py` 加上：
  - `--include-path-hosts`：将 `|http://www.dmm.com/netgame` 这类规则按整个宿主域名代理
  - `--widen-wildcards`：将 `||cdn*.i-scmp.com` 这类局部通配符放宽到父域（慎用，例如 `hum*.uchicago.edu/...` 带路径的仍会被跳过）
  - `--keep-subdomains`：不折叠已被父域覆盖的子域

## 本地运行测试

```bash
python convert.py --out-dir dist --exclude exclude.txt
```
