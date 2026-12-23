import re


BRAND = {"zh": "以渔数媒", "en": "EyuAgency"}
COMPANY = {
    "name": "杭州红八网络科技有限公司",
    "telegram": "yiyiyiads",
    "icp": "浙ICP备2026072808号-1",
    "icp_url": "https://beian.miit.gov.cn/",
}

# Only match standalone names in English article copy, leaving URLs and identifiers intact.
_OLD_NAMES = re.compile(
    r'(?<![\w./@=+-])(?:'
    r'"以渔数媒" \(Yoyu Media\)|以渔(?:数媒)?(?!\w)|'
    r'Yiyu(?: Digital Media| Digital| Media| Ads)?|Yiyumedias|Yoyu Media'
    r')(?![a-z0-9_/@+-]|\.\w)',
    re.IGNORECASE,
)


def english_brand(text):
    """Normalize historical translations for display without rewriting archived data."""
    return _OLD_NAMES.sub(BRAND["en"], text or "")
