"""浏览器: 用本机 Chrome + 专用 profile 复用登录态, 下载落到本机默认下载目录。

为什么不直接用日常 Chrome 的默认 profile:
- 日常 Chrome 运行时 profile 被锁, Playwright 起不来;
- Chrome 136+ 禁止自动化使用默认用户目录, 直接启动会失败。
所以用一份专用 profile: 首次跑手动点一次登录(浏览器会记住密码), 之后直接复用。
`--bootstrap-profile` 可以先从本机 Chrome 复制一份, 尝试免登录。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from playwright.sync_api import BrowserContext, Page, Playwright

from lingxing_download.config import PROFILE_DIR

# 业务页一定会渲染的结构(侧边菜单/表格表头); 登录页没有这两样, 用它区分「已进系统」。
# 故意不放 el-tabs: 登录页的「验证码登录 / 账号登录」就是 el-tabs。
APP_MARKERS = ".el-menu:visible, .el-table__header-wrapper:visible"


def local_chrome_user_data() -> Path:
    """本机 Chrome 的用户数据目录。"""
    local = os.environ.get("LOCALAPPDATA")
    base = Path(local) if local else Path.home() / "AppData" / "Local"
    return base / "Google" / "Chrome" / "User Data"


def default_download_dir() -> Path:
    """本机 Chrome 设置里配置的下载目录; 读不到就退到 ~/Downloads。"""
    pref = local_chrome_user_data() / "Default" / "Preferences"
    try:
        data = json.loads(pref.read_text(encoding="utf-8"))
        custom = (data.get("download") or {}).get("default_directory")
        if custom:
            return Path(custom)
    except (OSError, ValueError):
        pass
    return Path.home() / "Downloads"


def chrome_running() -> bool:
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq chrome.exe"],
            capture_output=True,
            text=True,
            timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "chrome.exe" in out.lower()


def bootstrap_profile(profile_dir: Path = PROFILE_DIR) -> None:
    """把本机 Chrome 的 Default profile 复制成专用 profile, 争取继承登录态。"""
    src = local_chrome_user_data()
    if not src.exists():
        raise SystemExit(f"没找到本机 Chrome 用户目录: {src}")
    if chrome_running():
        raise SystemExit(
            "复制 profile 前请先完全退出 Chrome(含后台进程), 再重试 --bootstrap-profile"
        )

    profile_dir.mkdir(parents=True, exist_ok=True)
    local_state = src / "Local State"  # cookie / 密码解密密钥在这里, 少它登录态就没了
    if local_state.exists():
        shutil.copy2(local_state, profile_dir / "Local State")

    ignore = shutil.ignore_patterns(
        "Cache",
        "Code Cache",
        "GPUCache",
        "DawnCache",
        "ShaderCache",
        "Service Worker",
        "GrShaderCache",
        "GraphiteDawnCache",
        "*.log",
    )
    shutil.copytree(src / "Default", profile_dir / "Default", dirs_exist_ok=True, ignore=ignore)
    print(f"[profile] 已从本机 Chrome 复制到 {profile_dir}")


class LoginRequired(RuntimeError):
    """无头模式撞上登录页: 不在这里干等, 交给调用方换可见窗口让人登录。"""


def launch(
    pw: Playwright,
    *,
    profile_dir: Path = PROFILE_DIR,
    download_dir: Path | None = None,
    headless: bool = False,
    slow_mo: int = 0,
) -> tuple[BrowserContext, Page, Path]:
    """启动本地 Chrome(持久化 profile), 返回 (上下文, 页面, 实际下载目录)。"""
    profile_dir.mkdir(parents=True, exist_ok=True)
    target = Path(download_dir) if download_dir else default_download_dir()
    target.mkdir(parents=True, exist_ok=True)

    args = [
        "--disable-blink-features=AutomationControlled",
        # 窗口在后台/被其它窗口盖住时, Chrome 会把定时器节流到 1s+, 下拉要等好几秒才弹,
        # 看起来就像「点不开」。关掉节流, 就不用靠把窗口抢到前台来提速了。
        "--disable-background-timer-throttling",
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-features=CalculateNativeWinOcclusion",
    ]
    common = dict(
        user_data_dir=str(profile_dir),
        channel="chrome",
        headless=headless,
        accept_downloads=True,
        slow_mo=slow_mo,
        args=args if headless else [*args, "--start-maximized"],
    )

    # 不设 downloads_path: 文件先落 Playwright 临时目录, 再由 download.save_as 落到目标目录,
    # 否则浏览器会先自动存一份, save_as 再产生同名副本
    if headless:
        # 无头没有真实窗口, no_viewport 不适用; 给个固定视口, 表格列宽与可见模式接近
        ctx = pw.chromium.launch_persistent_context(
            viewport={"width": 1600, "height": 1000}, **common
        )
    else:
        ctx = pw.chromium.launch_persistent_context(no_viewport=True, **common)
    ctx.set_default_timeout(30_000)
    # 去掉 navigator.webdriver 痕迹, 降低被风控识别的概率
    ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.set_default_navigation_timeout(90_000)  # 领星首屏资源多, 20s 不够
    return ctx, page, target


def open_logged_in(
    pw: Playwright,
    url: str,
    *,
    profile_dir: Path = PROFILE_DIR,
    download_dir: Path | None = None,
    headless: bool = False,
    slow_mo: int = 0,
    notify: Callable[[str], None] | None = None,
) -> tuple[BrowserContext, Page, Path]:
    """启动并确保已登录; 无头模式撞上登录页就自动换成可见窗口登录一次。

    网页端默认走无头(不弹窗不抢焦点), 只有登录态失效这一种情况才打扰用户。
    """
    ctx, page, target = launch(
        pw,
        profile_dir=profile_dir,
        download_dir=download_dir,
        headless=headless,
        slow_mo=slow_mo,
    )
    try:
        ensure_logged_in(page, url, interactive=not headless)
        return ctx, page, target
    except LoginRequired:
        if notify is not None:
            notify("[登录] 登录态已失效, 改成可见窗口, 请在弹出的 Chrome 里登录")
        try:
            ctx.close()
        except Exception:  # noqa: BLE001
            pass
        ctx, page, target = launch(
            pw,
            profile_dir=profile_dir,
            download_dir=download_dir,
            headless=False,
            slow_mo=slow_mo,
        )
        ensure_logged_in(page, url)
        return ctx, page, target


def ensure_logged_in(
    page: Page, url: str, timeout_s: int = 600, *, interactive: bool = True
) -> None:
    """打开页面; 如果落在登录页, 停下来等人手动登录(登录态存在 profile 里)。

    interactive=False(无头模式)时不能干等: 直接抛 LoginRequired, 由调用方换可见窗口。

    2026-12-09: goto 只等到 domcontentloaded, 领星的登录页是前端渲染, 这时密码框往往
    还没画出来。原来 goto 完立刻查一次, 会把登录页判成已登录, 于是整批在登录页上空转
    (每个任务都白等 15 秒报「页面上找不到文案: 重置」)。现在先等页面落定再判。
    """
    _goto(page, url)
    if not _wait_page_settled(page):
        return
    if not interactive:
        raise LoginRequired("无头模式撞上登录页, 需要先弹出可见窗口登录一次")

    # Chrome 已经记住账号密码, 登录页通常是填好的: 直接点「登录」, 不用人再动手
    print("[登录] 领星登录态已失效, 先试自动点「登录」(chrome 已记住密码)...")
    if try_auto_login(page):
        print("[登录] 已进入系统, 继续执行本批任务")
        _goto(page, url)
        _wait_page_settled(page)
        return

    print(
        f"[登录] 自动登录没成功, 请在弹出的 Chrome 里手动完成登录, "
        f"最多等待 {timeout_s // 60} 分钟(登录后本批任务自动继续)..."
    )
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if not need_login(page):
            print("[登录] 已进入系统, 继续执行本批任务")
            _goto(page, url)
            _wait_page_settled(page)
            return
        page.wait_for_timeout(2000)
    raise SystemExit("登录超时。重跑时会复用已保存的登录态; 若仍不行, 可加 --bootstrap-profile")


def try_auto_login(page: Page, timeout_s: float = 20.0) -> bool:
    """登录页上直接点「登录」, 靠 Chrome 记住的密码完成登录; 成功返回 True。

    只做一件事: 勾「阅读并同意」(没勾的话登录按钮点了没反应) → 点登录 → 等离开登录页。
    密码框是空的(Chrome 没自动填充)、按钮禁用、撞上滑块验证码或条款弹窗点不掉时,
    都返回 False, 由调用方退回人工登录 —— 不能因为自动登录失败就把人晾在那儿。
    """
    pwd = page.locator("input[type='password']").first
    try:
        if not pwd.count() or not pwd.is_visible():
            print("[登录] 登录页上没找到密码框, 交给人工登录")
            return False
        if not (pwd.input_value() or "").strip():
            # 有些 Chrome 配置要聚焦一下账号框才会把记住的密码填进来
            try:
                page.locator("input[type='text']").first.click(timeout=2000)
                page.wait_for_timeout(1500)
            except Exception:  # noqa: BLE001
                pass
        if not (pwd.input_value() or "").strip():
            print("[登录] 密码框是空的(Chrome 没填充已记住的密码), 交给人工登录")
            return False
    except Exception:  # noqa: BLE001
        return False

    _agree_terms(page)
    button = page.locator("button.loginBtn").first
    try:
        if not button.count():
            button = page.get_by_role("button", name="登录", exact=True).first
        if button.is_disabled():
            print("[登录] 登录按钮是禁用的(账号密码没填全), 交给人工登录")
            return False
        button.click(timeout=3000)
    except Exception as exc:  # noqa: BLE001
        print(f"[登录] 点「登录」失败: {type(exc).__name__}: {exc}")
        return False

    print("[登录] 已点「登录」, 等进入系统...")
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        page.wait_for_timeout(1000)
        if "/login" not in page.url.lower():
            return True
        # 条款弹窗(点登录后才弹): 有就点「同意并继续」
        _click_agree_dialog(page)
        if _captcha_visible(page):
            print("[登录] 登录页弹出了滑块验证码, 需要人工拖一下")
            return False
    print("[登录] 点了「登录」但 20 秒内还停在登录页, 交给人工登录")
    return False


def _agree_terms(page: Page) -> None:
    """勾上「阅读并同意」; 已经勾了就不动。"""
    boxes = page.locator("input[type='checkbox']")
    for i in range(min(boxes.count(), 5)):
        el = boxes.nth(i)
        try:
            if el.is_checked():
                return
            el.click(force=True, timeout=2000)
            print("[登录] 已勾选「阅读并同意」")
            return
        except Exception:  # noqa: BLE001
            continue


def _click_agree_dialog(page: Page) -> None:
    """条款/隐私弹窗的「同意并继续」(点登录后才可能出现, 最多两层)。"""
    for _ in range(2):
        btn = page.locator("button:visible").filter(has_text="同意并继续")
        if not btn.count():
            return
        try:
            btn.first.click(timeout=2000)
            print("[登录] 点了条款弹窗的「同意并继续」")
            page.wait_for_timeout(500)
        except Exception:  # noqa: BLE001
            return


def _captcha_visible(page: Page) -> bool:
    try:
        if page.locator("iframe[src*='captcha']:visible").count():
            return True
        return page.locator("text=请完成验证").count() > 0
    except Exception:  # noqa: BLE001
        return False


def _wait_page_settled(page: Page, settle_s: float = 8.0) -> bool:
    """等首屏渲染到能判断登录态为止; 返回 True 表示需要登录。

    登录特征优先(登录页也用 el-tabs 做登录方式切换, 只看业务结构会误判成已登录),
    业务结构出现即认为已登录; 两个都没认到就等到 settle_s 再判一次。
    """
    deadline = time.time() + settle_s
    while True:
        if need_login(page):
            return True
        try:
            if page.locator(APP_MARKERS).first.is_visible():
                return False
        except Exception:  # noqa: BLE001 - 页面正在导航时查询会抛, 继续轮询
            pass
        if time.time() >= deadline:
            return need_login(page)
        page.wait_for_timeout(400)


def _goto(page: Page, url: str, timeout: int = 90_000) -> None:
    """打开页面; domcontentloaded 超时但已经跳进领星时, 视为成功继续。"""
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    except Exception:
        if "lingxing.com" not in page.url:
            raise
        print(f"[提示] {url} 加载超时, 当前已在 {page.url}, 继续")


def need_login(page: Page) -> bool:
    """当前是不是停在登录页。

    2026-12-09: 只查密码框会漏判 —— 登录页是前端渲染的, 早查时框还没画出来。
    所以叠加三个信号: URL 落在 /login、可见密码框、登录页专属文案。
    """
    LOGIN_TEXTS = ("验证码登录", "账号登录", "忘记密码", "微信登录", "通行密钥")
    try:
        if "/login" in page.url.lower():
            return True
    except Exception:  # noqa: BLE001 - 页面正在导航时取 url 会抛
        pass
    try:
        if page.locator("input[type='password']").first.is_visible():
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        text = page.locator("body").inner_text(timeout=2000) or ""
    except Exception:  # noqa: BLE001
        return False
    return any(marker in text for marker in LOGIN_TEXTS)
