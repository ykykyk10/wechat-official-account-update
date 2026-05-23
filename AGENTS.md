# AGENTS.md — wechat-official-account-update

微信公众号自动发布工具。从 QQ 邮箱提取「清言日报」邮件，AI 封面图，Playwright 保存草稿至 mp.weixin.qq.com。

## 运行方式

所有操作默认通过 Docker 执行（依赖 Xvfb 虚拟显示器）：

```bash
# 构建
docker compose build

# 发布（完整流程）
sudo docker compose run --rm wechat-publisher python3 /app/scripts/publish.py

# 仅封面测试（跳过浏览器）
sudo docker compose run --rm wechat-publisher python3 /app/scripts/publish.py --cover-only

# 宿主机直接运行（需显示器）
python3 scripts/publish.py --headful
```

`publish_wrapper.sh` 是 watchdog 模式包装：成功静默退出（空输出），失败输出错误详情。用于 cron/no_agent 调度。

## 架构要点

- **入口**：`scripts/publish.py` → `src/wechat_publisher.py:publish()` (async)
- **核心模块**（按数据流）：`email_extractor` → `content_processor` → `cover_generator` → `wechat_publisher`
- **配置优先级**：环境变量 > `config.json` > 默认值。`.env` 由 docker-compose 加载，代码本身不读取 `.env`
- **Base 路径自动检测**：`src/config.py` 检查 `/app/scripts` 是否存在来判断 Docker 内/外
- **封面 Prompt 生成**：OpenAI 兼容格式 > Anthropic > Gemini > 内置模板
- **封面图片生成**：OpenAI 兼容 (DALL-E) > 智谱 CogView > Pillow 渐变 fallback
- **登录态**：`auth/mp_weixin_auth.json` 存储 Playwright storage_state，有效期约 2h

## Fallback 链（不阻断发布）

```
IMAP 失败 → qingyan_output/ 本地缓存
CogView 失败 → Pillow 渐变封面
封面全部失败 → 跳过封面继续发布
```

## 关键约定

- **没有 requirements.txt / pyproject.toml 依赖声明**：依赖只在 `docker/Dockerfile` 的 `pip install` 中定义（playwright, playwright-stealth, Pillow, requests）
- **没有可运行的测试**：`tests/` 目录已 gitignored，只有 `.pyc` 缓存
- **作者默认值**：`AUTHOR_NAME="铁拳无敌孙南山"`，`COLLECTION_NAME="雅思英文文章"`
- **封面缓存**：`auth/covers/_cache_index.json` 会按标题跳过已生成的封面；测试新封面代码需清除对应条目
- **旧脚本保留**：`scripts/` 下的 `wechat_qingyan_publish.py`, `qingyan_daily.py`, `cover_generator.py` 是过渡期保留的旧版，不应修改
- **日志格式**：统一使用 `src.config.setup_logging(name)`；`logger.debug()` 默认 INFO 级别不可见

## 首次使用与登录

```bash
# 扫码登录（二维码发至邮箱）
sudo docker compose run --rm wechat-publisher python3 /app/scripts/wechat_auth_capture.py

# 检查登录态（返回 HEALTHY / EXPIRED / BLOCKED）
sudo docker compose run --rm wechat-publisher python3 /app/scripts/wechat_login.py
```

## 现有文档

- `CLAUDE.md` — 项目级说明（命令、配置、路径约定），内容与 README 有重叠
- `SKILL.md` — OpenCode skill 定义（环境和流程参考），用于 `opencode.json` 引用
- `README.md` / `README.en.md` — 完整文档

## .gitignore 关键项

`auth/*`, `config.json`, `.env`, `tests/`, `qingyan_output/`, `docs/plans/`, 各类一次性调试脚本均在 gitignore 中。

## 修改注意事项

1. 不要修改 `tests/` — 已 gitignored，测试不在此运行
2. 不要修改旧版过渡脚本（`scripts/wechat_qingyan_publish.py` 等）
3. Docker 命令需 `sudo`（已 NOPASSWD 配置）；但 `publish_wrapper.sh` 内部自带 `sudo`
4. `QINGYAN_FOLDER` 中文文件夹名存在 IMAP UTF-7 编码问题，推荐设为 `"INBOX"`
