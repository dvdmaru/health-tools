#!/usr/bin/env python3
"""頁內行為事件的守門：只准送清單上的事件名，而且不准帶任何參數。

本站不蒐集民眾健康資料（MODEL.md §4）。事件一旦帶參數，讀者輸入的項目、數值或問題就可能
跟著送到 GA4，而頁面看起來完全正常。所以這裡掃的是「每一個送事件的呼叫長什麼樣」，
只要不是 `window.gtag?.('event', '<清單上的名字>')` 這個形狀就紅。
"""
import importlib.util
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

# 事件名 → 唯一可以送它的檔案
EVENTS = {
    "report_item_found": "templates/report-search.html",
    "question_to_worksheet": "templates/worksheet-selection.js",
    "worksheet_print": "templates/worksheet-selection.js",
}
EXACT_CALL = re.compile(r"window\.gtag\?\.\('event', '([a-z_]+)'\);")
# healthlib.ga_snippet 的標準安裝片段，不是事件
INSTALL_LINES = ("function gtag(){dataLayer.push(arguments);}", "gtag('js', new Date());", "gtag('config', '{gid}');",
                 "window.dataLayer = window.dataLayer || [];")


def sources() -> dict:
    files = [*(ROOT / "templates").glob("*.js"), *(ROOT / "templates").glob("*.html"),
             *(ROOT / "scripts").glob("*.py")]
    return {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8") for p in files}


def violations(text: str) -> list:
    """扣掉合格的事件呼叫與安裝片段後，任何殘留的 gtag／dataLayer 用法都是違規。"""
    rest = EXACT_CALL.sub("", text)
    for line in INSTALL_LINES:
        rest = rest.replace(line, "")
    return re.findall(r".*(?:\bgtag\s*(?:\?\.)?\s*\(|dataLayer).*", rest)


class PageEvents(unittest.TestCase):
    def test_only_listed_events_each_sent_from_one_place(self):
        found = [(name, rel) for rel, text in sources().items() for name in EXACT_CALL.findall(text)]
        self.assertEqual(sorted(EVENTS.items()), sorted(found))

    def test_no_event_carries_parameters_or_uses_another_shape(self):
        bad = {rel: v for rel, text in sources().items() if (v := violations(text))}
        self.assertEqual({}, bad)

    def test_negative_control_parameters_and_variants_are_caught(self):
        for snippet in (
            "window.gtag?.('event', 'report_item_found', {item: query});",
            "window.gtag?.('event', name);",
            "gtag('event', 'worksheet_print');",
            "gtag('config', 'G-X', {user_id: v});",
            "window.dataLayer.push({event: 'x', value: raw});",
        ):
            with self.subTest(snippet=snippet):
                self.assertTrue(violations(snippet))

    def test_value_locator_stays_silent(self):
        spec = importlib.util.spec_from_file_location("_gen_ind_events", ROOT / "scripts/gen-indicator.py")
        gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gen)
        self.assertNotIn("gtag", gen.VALUE_LOCATOR_JS)
        # 別的檔案也不准去監聽數值輸入框
        watchers = [rel for rel, text in sources().items()
                    if rel != "scripts/gen-indicator.py" and "vloc-input" in text]
        self.assertEqual([], watchers)

    def test_csp_lets_ga4_receive_but_not_ad_hosts(self):
        """2026-12-24：事件有觸發、CSP 卻擋掉 analytics.google.com，GA4 收不到。

        `*.analytics.google.com` 不含 `analytics.google.com` 本身，兩個都要列。
        """
        text = (ROOT / "public-health/_headers").read_text(encoding="utf-8")
        hosts = re.search(r"(?m)^\s+Content-Security-Policy:.*?connect-src ([^;]+);", text)[1].split()
        for host in ("https://*.google-analytics.com", "https://analytics.google.com",
                     "https://*.analytics.google.com"):
            self.assertIn(host, hosts)
        self.assertEqual([], [h for h in hosts if "doubleclick" in h or h.endswith("//*.google.com")
                              or h.endswith("//www.google.com")])

    def test_csp_external_script_hosts_are_exactly_the_approved_ones(self):
        """外部腳本能讀到頁面內容，所以白名單整份釘住；要再加主機先問 Charlie。"""
        text = (ROOT / "public-health/_headers").read_text(encoding="utf-8")
        policies = re.findall(r"(?m)^\s+Content-Security-Policy:(.*)$", text)
        self.assertEqual(1, len(policies))
        hosts = re.search(r"script-src ([^;]+);", policies[0])[1].split()
        self.assertEqual(
            {"'self'", "'unsafe-inline'", "https://www.googletagmanager.com",
             "https://*.googletagmanager.com", "https://static.cloudflareinsights.com"},
            set(hosts))


if __name__ == "__main__":
    unittest.main()
