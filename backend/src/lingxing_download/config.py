"""领星 ERP 导出配置: 页面地址、任务表、国家别名、页面文案。

页面改版或按钮文案变化时, 优先只改本文件(以及 pages/ 里的定位逻辑)。
"""

from __future__ import annotations

import datetime as dt
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

BASE_URL = "https://erp.lingxing.com"
LISTING_URL = f"{BASE_URL}/erp/listing"
PERFORMANCE_URL = f"{BASE_URL}/erp/productExpressionNew"
SALES_STAT_URL = f"{BASE_URL}/erp/mreport/salesStat"
DOWNLOAD_CENTER_URL = f"{BASE_URL}/erp/muser-v3/downloadCenter"

TOOL_DIR = Path(__file__).resolve().parent
# 新仓自己的数据目录(backend/state/ 已 gitignore): 默认 profile 与清单都写这里,
# 不写老站目录(老站只读), 也不落到 backend/src 或 site-packages。
_STATE_ROOT = Path(__file__).resolve().parents[2] / "state" / "lingxing"
_LEGACY_DATA_DIR = Path(r"D:\lixingjun\maxtexh自动化\lingxing_download")
_LEGACY_PROFILE_DIR = _LEGACY_DATA_DIR / ".chrome-profile"
_PROFILE_COPY_IGNORE = ("lockfile", "SingletonLock", "SingletonCookie", "SingletonSocket")


def resolve_data_dirs(
    environ: dict[str, str] | None = None,
) -> tuple[Path, Path]:
    """解析 (PROFILE_DIR, LOG_DIR): 默认 backend/state/lingxing, 环境变量覆盖(空串当未设置)。"""
    env = os.environ if environ is None else environ
    profile = (env.get("LINGXING_PROFILE_DIR") or "").strip()
    logs = (env.get("LINGXING_LOG_DIR") or "").strip()
    return (
        Path(profile) if profile else _STATE_ROOT / "profile",
        Path(logs) if logs else _STATE_ROOT / "logs",
    )


def ensure_profile_ready(profile_dir: Path | str | None = None) -> Path:
    """首次使用默认 profile 目录时, 只读复制老站已登录 profile 复用登录态。

    只复制到默认位置; 目标已存在 / 老站不存在 / 复制失败都忽略(用户首次手动登录即可)。
    跳过 Chrome 锁文件, 避免把老站的锁带过来。
    """
    profile = Path(PROFILE_DIR if profile_dir is None else profile_dir)
    try:
        if profile.exists():
            return profile
        if profile.resolve() != (_STATE_ROOT / "profile").resolve():
            return profile
        if not _LEGACY_PROFILE_DIR.is_dir():
            return profile
        profile.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(
            _LEGACY_PROFILE_DIR,
            profile,
            ignore=shutil.ignore_patterns(*_PROFILE_COPY_IGNORE),
        )
    except Exception:  # noqa: BLE001 - 复制失败不阻塞, 让用户首次登录即可
        pass
    return profile


PROFILE_DIR, LOG_DIR = resolve_data_dirs()

ALL = "ALL"

# 日期口径: 结束日 = 今天 - 2; 起始日 = 结束日 - 29 (含头尾共 30 天)
# 例: 今天 2026-12-03 -> 2026-11-02 ~ 2026-12-01
DATE_END_OFFSET_DAYS = 2
DATE_RANGE_DAYS = 30


def default_date_range(today: dt.date | None = None) -> tuple[dt.date, dt.date]:
    """默认日期范围: (t-2 往前推 30 天) 的起点与终点。"""
    today = today or dt.date.today()
    end = today - dt.timedelta(days=DATE_END_OFFSET_DAYS)
    start = end - dt.timedelta(days=DATE_RANGE_DAYS - 1)
    return start, end


# 国家级联选择器里的文案 -> 内部国家代码。页面显示别的写法就往里加。
COUNTRY_ALIASES: dict[str, tuple[str, ...]] = {
    "US": ("美国", "美国站", "United States"),
    "CA": ("加拿大", "Canada"),
    "MX": ("墨西哥", "Mexico"),
    "BR": ("巴西", "Brazil"),
    "GB": ("英国", "United Kingdom", "UK"),
    "DE": ("德国", "Germany"),
    "FR": ("法国", "France"),
    "IT": ("意大利", "Italy"),
    "ES": ("西班牙", "Spain"),
    "NL": ("荷兰", "Netherlands"),
    "SE": ("瑞典", "Sweden"),
    "PL": ("波兰", "Poland"),
    "BE": ("比利时", "Belgium"),
    "IE": ("爱尔兰", "Ireland"),
    "TR": ("土耳其", "Turkey"),
    "AE": ("阿联酋", "阿拉伯联合酋长国", "United Arab Emirates", "阿联酋站"),
    "SA": ("沙特阿拉伯", "沙特", "Saudi Arabia"),
    "EG": ("埃及", "Egypt"),
    "JP": ("日本", "Japan"),
    "AU": ("澳洲", "澳大利亚", "Australia"),
    "SG": ("新加坡", "Singapore"),
    "IN": ("印度", "India"),
}


# 国家级联里的父分组(2026-12-04 实测): 先 hover 对应分组直接取子项,
# 省掉「逐个 hover 全部 9 个父节点再找」的遍历。找不到就走全遍历兜底。
# 注意巴西在北美洲组里, 没有「南美洲」这一项。
COUNTRY_GROUP: dict[str, str] = {
    "US": "北美洲",
    "CA": "北美洲",
    "MX": "北美洲",
    "BR": "北美洲",
    "GB": "欧洲",
    "DE": "欧洲",
    "FR": "欧洲",
    "IT": "欧洲",
    "ES": "欧洲",
    "NL": "欧洲",
    "SE": "欧洲",
    "PL": "欧洲",
    "BE": "欧洲",
    "IE": "欧洲",
    "TR": "欧洲",
    "EG": "欧洲",
    "JP": "日本",
    "AU": "澳洲",
    "AE": "阿联酋",
    "SG": "新加坡",
    "SA": "沙特阿拉伯",
    "IN": "印度",
}


def country_aliases(code: str) -> tuple[str, ...]:
    """国家代码 -> 页面上可能出现的文案。"""
    key = code.strip().upper()
    if key not in COUNTRY_ALIASES:
        raise KeyError(f"未知国家代码 {code!r}, 可选: {', '.join(COUNTRY_ALIASES)}")
    return COUNTRY_ALIASES[key]


@dataclass(frozen=True)
class Task:
    """一个导出任务 = 一个页面 + 一组筛选条件。"""

    name: str
    page: str  # listing / performance / sales_stat
    countries: tuple[str, ...] | str = ALL  # 国家代码元组; ALL = 全选
    dim: str | None = None  # 产品表现/销量统计: ASIN / MSKU / SKU ...
    currency: str | None = None  # 产品表现: 原币种 / CNY
    granularity: str | None = None  # 产品表现: 日 / 周 / 月; 销量统计: 按天 / 按周 ...
    # 销量统计导出弹窗的「展示维度」: 分列显示 / 分表显示(分列只支持按天)
    display: str | None = None
    # 销量统计页面上的指标单选: 销量 / 订单量 / 销售额(只影响页面展示, 导出口径在弹窗里)
    metric: str | None = None
    use_date_range: bool = False
    # 多区间导出时由上层逐份填入; 为空则用调用方传的 start/end
    start: dt.date | None = None
    end: dt.date | None = None

    def __post_init__(self) -> None:
        # ("US") 在 Python 里就是字符串 "US", 会被逐字符遍历成 U/S, 单个站点必须写 ("US",)
        if isinstance(self.countries, str) and self.countries != ALL:
            raise TypeError(
                f"任务 {self.name!r}: countries 必须是元组, 单个站点也要写 (\"{self.countries}\",); "
                f'写成 ("{self.countries}") 会退化成字符串, 被逐字符遍历。全选请用 ALL'
            )

    @property
    def url(self) -> str:
        if self.page == "sales_stat":
            return SALES_STAT_URL
        return LISTING_URL if self.page == "listing" else PERFORMANCE_URL

    def file_stem(self, start: dt.date | None = None, end: dt.date | None = None) -> str:
        """落盘文件名(不含后缀), 统一以报告类型开头:

        - 产品表现: `产品表现 ASIN 日 2026.11.03-2026.12.02 US+DE+AU`
        - 销量统计: `销量统计-MSKU-分列显示 按天 2026.12.01-2026.12.05 US`
          (前缀必须保持「销量统计-维度-分列/分表显示」, 关系表按这个模式认来源)
        - Listing:  `Listing US+DE`(Listing 导出不按日期筛选, 不带日期段)

        补下载时靠 manifest 里的任务配置 + 日期范围重建同一个名字, 所以两边必须走这一个方法。
        """
        start = self.start or start
        end = self.end or end
        sites = "+".join(self.countries) if isinstance(self.countries, tuple) else "全站"
        span = (
            f"{start:%Y.%m.%d}-{end:%Y.%m.%d}"
            if self.use_date_range and start and end
            else ""
        )
        if self.page == "sales_stat":
            head = f"销量统计-{self.dim or 'MSKU'}-{self.display or '分列显示'}"
            parts = [head, self.granularity or "按天", span, sites]
        elif self.page == "performance":
            parts = ["产品表现", self.dim or "ASIN", self.granularity or "总", span, sites]
        else:
            parts = ["Listing", span, sites]
        return " ".join(part for part in parts if part)


TASKS: dict[str, Task] = {
    # ---- Listing ----
    "listing_us": Task(name="listing_us", page="listing", countries=("US",)),
    "listing_op_tb": Task(
        name="listing_op_tb",
        page="listing",
        countries=("US", "MX", "JP", "SA", "AE"),
    ),
    "listing_all": Task(name="listing_all", page="listing", countries=ALL),
    "listing_jp": Task(name="listing_jp", page="listing", countries=("JP",)),  # 单站点测试用
    # ---- 产品表现 (任务名英文, 文件名走 file_stem 用中文) ----
    "product_performance_asin_day": Task(
        name="product_performance_asin_day",
        page="performance",
        dim="ASIN",
        currency="原币种",
        granularity="日",
        use_date_range=True,
    ),
    "product_performance_msku_day": Task(
        name="product_performance_msku_day",
        page="performance",
        dim="MSKU",
        currency="CNY",
        granularity="日",
        use_date_range=True,
    ),
    "product_performance_msku_month": Task(
        name="product_performance_msku_month",
        page="performance",
        dim="MSKU",
        currency="CNY",
        granularity="月",
        use_date_range=True,
    ),
    "product_performance_msku_all": Task(
        name="product_performance_msku_all",
        page="performance",
        dim="MSKU",
        currency="CNY",
        granularity="总",
        use_date_range=True,
    ),
    # ---- 销量统计(站点在页面上选, 一个站点一个任务; 只有按天, 分列显示) ----
    "sales_stat_msku": Task(
        name="sales_stat_msku",
        page="sales_stat",
        dim="MSKU",
        display="分列显示",
        metric="销量",
        currency="CNY",
        granularity="按天",
        use_date_range=True,
    ),
}

# 导出前页面需要点击/勾选的文案。找不到就改这里, 不用动逻辑。
TEXT: dict[str, tuple[str, ...]] = {
    "child_body": ("子体",),
    "reset": ("重置",),
    "country_label": ("国家",),
    "export": ("导出",),
    "select_all": ("全选",),
    "confirm": ("确定", "确认", "立即导出", "开始导出"),
    "download": ("下载",),
    "ready": ("已完成", "可下载", "生成成功", "导出成功"),
    "pending": ("生成中", "处理中", "排队中", "等待中", "未生成", "导出中"),
    "failed": ("失败", "异常"),
}
