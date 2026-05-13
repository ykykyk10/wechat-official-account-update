#!/bin/bash
# Hermes 环境清理脚本
# 优化自动化任务后的环境清理

set -u
set -o pipefail

# 路径定义
AUTH_DIR="$HOME/claude_workspace/wechat_publish/auth"
PLAYWRIGHT_CACHE="$HOME/.cache/ms-playwright"
TEMP_QR="/tmp/wechat_qrcode.png"
X11_LOCK="/tmp/.X99-lock"

# 临时容器名
TMP_CONTAINERS=("wechat_login_tmp" "hermes_publisher")

# 颜色定义
BLUE='\033[1;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

log() {
    echo -e "${BLUE}[Cleanup]${NC} $1"
}

warn() {
    echo -e "${YELLOW}[Warning]${NC} $1"
}

cleanup_light() {
    log "执行轻量清理 (Light Cleanup)..."
    
    # 1. 清理临时文件
    rm -f "$TEMP_QR" "$AUTH_DIR/qrcode.png" "$X11_LOCK"
    log "✓ 临时二维码及 X11 锁已清除"

    # 2. 清理临时 Docker 容器
    for container in "${TMP_CONTAINERS[@]}"; do
        if sudo docker rm -f "$container" > /dev/null 2>&1; then
            log "✓ 容器 $container 已移除"
        fi
    done
}

cleanup_deep() {
    local force=$1
    
    if [[ "$force" != "true" ]]; then
        warn "!!! 警告：深度清理将删除所有登录态，下次运行需要重新扫码 !!!"
        read -p "确定要继续吗? (y/n): " confirm
        if [[ "$confirm" != "y" ]]; then
            log "操作已取消"
            return 1
        fi
    fi

    # 深度清理包含轻量清理
    cleanup_light

    log "执行深度清理 (Deep Cleanup)..."
    
    # 3. 删除浏览器配置文件和 Auth Token
    rm -rf "$AUTH_DIR/browser_profile"
    rm -f "$AUTH_DIR/mp_weixin_auth.json"
    log "✓ 登录状态 (Profile/JSON) 已清除"

    # 4. 删除 Playwright 浏览器缓存
    rm -rf "$PLAYWRIGHT_CACHE"
    log "✓ Playwright 浏览器缓存已清除"
}

usage() {
    echo "用法: $0 [选项]"
    echo "选项:"
    echo "  --deep    执行深度清理 (删除登录状态和缓存)"
    echo "  --force, -y  强制执行深度清理，跳过确认提示"
    echo "  -h, --help   显示帮助信息"
    exit 0
}

# 参数解析
DEEP=false
FORCE=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --deep) DEEP=true; shift ;;
        --force|-y) FORCE=true; shift ;;
        -h|--help) usage ;;
        *) echo "未知选项: $1"; usage ;;
    esac
done

if [[ "$DEEP" == "true" ]]; then
    cleanup_deep "$FORCE"
else
    cleanup_light
fi

log "清理完成。"
