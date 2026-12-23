# 以渔数媒搜索收录与文章发布

## 本地预览

运行 `python3 search_tools.py` 只读分析本地文章库，列出下一批每组的首选题和备选题。预览不读取 Google 数据，不发布文章、不提交网址，也不调用生成模型。

中文首页默认带有 `eyuagency.com` 的百度公开验证标记，独立构建和 GitHub Actions 构建使用相同的默认值。站点验证须在百度搜索资源平台完成。旧域名的普通页面会 301 跳转到新域名对应路径，验证文件和文章数据接口继续可用。

## GitHub Actions 设置

在站点归属和权限确认后，按需配置下列仓库变量。Google 的两项服务默认关闭。百度任务使用单独的开关和密钥。

| Variables | 用途 |
| --- | --- |
| DOGTOKEN_MODEL | 日更文章使用的模型，留空时为 `deepseek-flash`。仅填写当前令牌可用的模型名 |
| GOOGLE_SITE_VERIFICATION | Google 网址前缀资源的公开 HTML 验证值 |
| BAIDU_SITE_VERIFICATION | 可选。留空时使用新站公开验证值 `codeva-Uan3pojQIM`，需要更换时填写新的 HTML 验证值 |
| GSC_PROPERTY | 默认使用 `https://eyuagency.com/`，域名资源填 `sc-domain:eyuagency.com` |
| GSC_SITEMAP_ENABLED | 设为 `true` 后在 Cloudflare 部署成功后查询地图状态。仅在未登记且正式地图可用时提交 |
| GSC_METRICS_ENABLED | 设为 `true` 后在每日选题前读取 Google 网页搜索表现 |
| BAIDU_PUSH_ENABLED | 设为 `false` 可暂停整个工作流。未配置新站密钥时仅预览 |
| BAIDU_BATCH_LIMIT | 每日任务默认上限 10，可设为 1 到 10。手工文件模式默认每批 3 条 |

需要自动化时，将下列私密配置保存在 GitHub Actions Secrets 中。不要提交到 Git、写进站点文件或粘贴到对话中。

- `DOGTOKEN_API_KEY` 用于每天生成文章。使用 DogToken 的 `https://api.dogtoken.ai/v1/chat/completions` 接口，密钥只注入文章生成步骤。遇到 HTTP 401、402、403 会停止本批后续调用，请检查密钥、套餐及模型权限。网络超时、限流和服务端错误最多请求 3 次。
- `GSC_SERVICE_ACCOUNT_JSON` 使用已启用 Search Console API 的服务账号 JSON。先在已验证的站点给该账号授予对应权限。仅做报告时可只开读取功能。
- `BAIDU_PUSH_TOKEN_EYUAGENCY` 仅在百度完成 `https://eyuagency.com` 验证、准备启用真实推送后配置，使用该站的普通收录 API 令牌。工作流将它映射到脚本的 `BAIDU_PUSH_TOKEN` 环境变量，不再读取旧站同名 Secret。定时任务沿用百度 HTTP 接口，令牌在传输时为明文，接口请求禁止跳转。

## 收录与结果核对

1. 发布后核对 [站点地图](https://eyuagency.com/sitemap.xml) 和 [robots.txt](https://eyuagency.com/robots.txt)。确认主域名下页面可访问，并在两个平台完成验证。
2. 在 [Google Search Console](https://search.google.com/search-console/) 提交地图，或启用自动登记。已配置服务账号时，`python3 search_tools.py google-status` 只读查询，`python3 search_tools.py google-sync` 会在地图缺失时尝试登记。地图被接收后，仍应通过网址检查核实网页索引状态。
3. 可在 [百度搜索资源平台](https://ziyuan.baidu.com/linksubmit/index) 的普通收录中按权限提交地图。站点地图和普通链接的配额分开计算。百度接收推送后仍需抓取、评估才能收录。

## 百度每日推送

- 时间均为北京时间。`Daily SEO Articles` 计划在每天 00:00 启动，GitHub 可能延迟调度。该任务结束后触发 `Baidu daily submission`，发布失败时也会检查线上已有页面。08:17 再检查一次，如果文章仍在发布，等发布任务结束后再推送。
- 从正式站点地图中选出产品介绍、行业动态和按 ID 从新到旧排列的中文文章。只推送未登记且返回 200、规范地址一致、允许索引的页面。当天最多 10 条，收到百度零余额或超额回复就停止。其他错误会使任务失败并尽量保存已确认的结果。
- `codex/baidu-push-state` 分支的 `accepted.tsv` 逐行保存接收日期和公开网址。保留旧域名记录，只有 `https://eyuagency.com/` 的网址用于本次推送和当日额度计算。站外手动提交不会自动写入记录。
- 在 Actions 中手动运行时默认勾选 `preview`，只检查下一批候选，不提交也不计入记录。修改推送脚本或工作流并推到 main 时也只做预览。取消勾选后按当天剩余额度运行。手动使用旧的 `python3 search_tools.py baidu --file 待补交.txt` 时仅支持中文文章，默认使用 HTTPS，且不会更新自动任务记录。

## 选题和内容质量

每天按下表顺序生成，每组最多 1 篇，每篇包含中英文两个版本。选题和英文对应词维护在 `editorial.py`，写作形式和链接维护在 `agent.py`。

| 组别 | 选题范围 |
| --- | --- |
| P0 核心产品（6 个） | 海外广告账户管理系统、Facebook广告账户管理系统、Google广告账户管理系统、TikTok广告账户管理系统、出海广告代理商管理系统、海外广告账户管理SaaS |
| P1 功能方案（8 个） | 广告代理商ERP系统、广告账户批量充值系统、海外广告资金管理系统、广告账户自动充值系统、广告代理商财务对账系统、多渠道广告数据管理平台、广告账户余额监控系统、海外广告虚拟卡管理平台 |
| 行业知识（15 个） | 跨平台账户管理、批量充值、账户调额、团队交接、Telegram 协作、虚拟卡、工单管理、多币种对账、账户开户、资金流水、账户异常、客户管理、消耗分析、余额预警、财务对账 |

- 各组独立按最近 12 篇、90 篇和全部公开文章的覆盖次数排序。同分时优先选择更久未写的主题。新文章将选题写入 `seo_keywords` 首项，首项无法识别时按标题推断。保留旧文、原有网址和历史阅读数，新文章浏览量从 0 开始。
- 商业文章按同主题的历史篇数轮换选型、系统对比、采购指南、成本分析、场景解决方案、功能解析、采购问答、操作指南和业务痛点。以采购方的验证需求为切入点，避免将关键词写成产品承诺。
- 三组新文章都需要在正文段落中结合具体场景自然提及品牌 1 至 2 次。中文首次写「以渔数媒（EyuAgency）」，再次写「以渔数媒」。英文统一写「EyuAgency」。标题、摘要和文末推荐不计入次数。程序会检查旧品牌、旧域名和最近 12 篇文章中的相似品牌段落，包含本批已通过的文章。历史文章保留原文。
- 模型不添加链接。正文通过检查后，程序根据选题、标题和文章形式，在文末添加产品演示、定价、实用工具或公司介绍链接。英文版优先链接到英文页面，公司介绍目前仅有中文版。
- 商业文章的中文标题、摘要、正文均需包含核心词，英文标题或摘要需包含对应英文词。`seo_keywords` 仍为逗号分隔的字符串，依次存放中文核心词、英文对应词和 3 至 5 个不同的长尾词。
- 启用 Google 数据后，按预设主题汇总截至 3 天前的 28 天查询数据，最多读取 25,000 行。展示达到 1,000 次的主题适度增加优先级，平均排名在第 11 至 20 位的主题额外加权。一个查询可匹配多个主题，汇总不可相加作为全站指标。原始查询不会发送给写作模型。未配置或读取失败时仅按本地内容覆盖选题。
- 生成前提供同主题和近期标题。生成后核对中英文标题和正文，拒绝测试占位、正文重复、英文缺失和高度相似的改写。每组最多尝试生成 3 次。首选题连续两次未通过解析或质量检查时，最后一次改用同组备选题。只发布通过检查的文章，整批均未通过时不启动发布。
- 本地查看主题汇总可运行 `python3 search_tools.py metrics`，该命令需要已授权的服务账号。普通文章通过站点地图供 Google 发现。

相关说明见 [Google 站点验证](https://support.google.com/webmasters/answer/9008080?hl=zh-Hans)、[站点地图提交](https://developers.google.com/webmaster-tools/v1/sitemaps/submit)、[搜索分析查询](https://developers.google.com/webmaster-tools/v1/searchanalytics/query) 和 [百度普通收录说明](https://ziyuan.baidu.com/college/articleinfo?id=3076)。
