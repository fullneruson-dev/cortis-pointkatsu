"""マクロミル アンケート自動回答スクリプト"""

import json
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PwTimeout

load_dotenv()

EMAIL = os.environ["MACROMILL_EMAIL"]
PASSWORD = os.environ["MACROMILL_PASSWORD"]
LINE_TOKEN = os.getenv("LINE_TOKEN", "")

LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(
            LOG_DIR / f"{datetime.now():%Y%m%d_%H%M%S}.log", encoding="utf-8"
        ),
    ],
)
log = logging.getLogger(__name__)

MYPAGE_URL = "https://monitor.macromill.com/airs/exec/showMonitorMyPageAction.do"

JS_COLLECT_URLS = """
() => {
    var urls = [];
    document.querySelectorAll('[onclick]').forEach(el => {
        var oc = el.getAttribute('onclick');
        if (oc) {
            var m = oc.match(/window\\.open\\(['"]([^'"]+)['"]/);
            if (m && (m[1].includes('tbAction') || m[1].includes('smartRsAction'))) {
                urls.push(m[1]);
            }
        }
    });
    return urls;
}
"""

JS_AUTO_ANSWER = """
() => {
    // unhide matrix selections
    document.querySelectorAll('.matrix-selections').forEach(d => {
        d.classList.remove('hidden');
        d.style.display = '';
    });

    // unhide all inputs
    document.querySelectorAll('input,textarea').forEach(el => {
        var e = el;
        while (e) {
            if (window.getComputedStyle(e).display === 'none') e.style.display = 'block';
            e = e.parentElement;
        }
    });

    // radio: select last option per group
    var g = {};
    document.querySelectorAll('input[type="radio"]').forEach(r => {
        if (!g[r.name]) g[r.name] = [];
        g[r.name].push(r);
    });
    Object.values(g).forEach(grp => {
        var last = grp[grp.length - 1];
        var lbl = last.closest('label') || document.querySelector('label[for="' + last.id + '"]');
        if (lbl) lbl.click();
        else {
            last.checked = true;
            last.dispatchEvent(new Event('change', { bubbles: true }));
        }
    });

    // checkbox: if >5 unique names → check only last of each; else check last per group
    var ac = [...document.querySelectorAll('input[type="checkbox"]')];
    if ([...new Set(ac.map(c => c.name))].length > 5) {
        ac.forEach(c => { c.checked = false; });
        if (ac.length) {
            ac[ac.length - 1].checked = true;
            ac[ac.length - 1].dispatchEvent(new Event('change', { bubbles: true }));
        }
    } else {
        var cg = {};
        ac.forEach(c => {
            if (!cg[c.name]) cg[c.name] = [];
            cg[c.name].push(c);
        });
        Object.values(cg).forEach(grp => {
            var last = grp[grp.length - 1];
            last.checked = true;
            last.dispatchEvent(new Event('change', { bubbles: true }));
        });
    }

    // text/textarea: fill default
    document.querySelectorAll('textarea,input[type="text"]').forEach(t => {
        if (!t.value && t.name !== 'alertDetail') {
            t.value = '特に気になることはありません。';
            t.dispatchEvent(new Event('input', { bubbles: true }));
        }
    });

    // submit
    document.querySelector('form')?.submit();
    return document.body.innerText.includes('ありがとうございました');
}
"""


def line_notify(message: str) -> None:
    if not LINE_TOKEN:
        log.info("LINE_TOKEN未設定のため通知スキップ")
        return
    try:
        requests.post(
            "https://notify-api.line.me/api/notify",
            headers={"Authorization": f"Bearer {LINE_TOKEN}"},
            data={"message": message},
            timeout=10,
        )
    except Exception as e:
        log.warning(f"LINE通知失敗: {e}")


def login(page):
    log.info("ログイン開始")
    page.goto("https://monitor.macromill.com/", wait_until="domcontentloaded", timeout=30000)
    time.sleep(2)

    # ログインフォームはiframe内にある
    login_frame = None
    for frame in page.frames:
        if "index_onlyform" in frame.url:
            login_frame = frame
            break

    if login_frame:
        log.info("iframe内ログインフォーム検出")
        login_frame.fill('input[name="userId"]', EMAIL, timeout=10000)
        login_frame.fill('input[name="password"]', PASSWORD)
        login_frame.click('button[type="submit"]')
    else:
        log.info("直接ログインページへ遷移")
        page.goto(
            "https://monitor.macromill.com/index_onlyform_nologo.html",
            wait_until="domcontentloaded", timeout=30000,
        )
        page.fill('input[name="userId"]', EMAIL, timeout=10000)
        page.fill('input[name="password"]', PASSWORD)
        page.click('button[type="submit"]')

    page.wait_for_url("**/showMonitorMyPageAction**", timeout=20000)
    log.info("ログイン成功")


def collect_survey_urls(page) -> list[str]:
    page.goto(MYPAGE_URL, wait_until="domcontentloaded", timeout=30000)
    time.sleep(2)
    urls = page.evaluate(JS_COLLECT_URLS)
    log.info(f"アンケートURL {len(urls)}件取得")
    return urls


def answer_survey(page, url: str) -> bool:
    if url.startswith("/"):
        url = "https://monitor.macromill.com" + url
    log.info(f"回答開始: {url}")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
    except PwTimeout:
        log.warning(f"ページ読み込みタイムアウト: {url}")
        return False

    for attempt in range(1, 31):
        time.sleep(1)
        try:
            done = page.evaluate(JS_AUTO_ANSWER)
        except Exception as e:
            log.warning(f"  attempt {attempt} error: {e}")
            break

        if done:
            log.info(f"  完了 (attempt {attempt})")
            return True

        try:
            page.wait_for_load_state("domcontentloaded", timeout=5000)
        except PwTimeout:
            pass

    log.warning(f"  30回試行で未完了: {url}")
    return False


def main():
    log.info(f"=== マクロミル自動回答 開始 {datetime.now():%Y-%m-%d %H:%M:%S} ===")
    completed = 0
    errors = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        )
        page = context.new_page()

        try:
            login(page)
            urls = collect_survey_urls(page)

            for url in urls:
                try:
                    if answer_survey(page, url):
                        completed += 1
                    else:
                        errors += 1
                except Exception as e:
                    log.error(f"アンケートエラー: {e}")
                    errors += 1
                    # セッション切れの可能性 → 再ログイン
                    try:
                        login(page)
                    except Exception:
                        log.error("再ログイン失敗、終了")
                        break

        except Exception as e:
            log.error(f"致命的エラー: {e}")
        finally:
            browser.close()

    summary = f"\n完了: {completed}件 / エラー: {errors}件 / 実行: {datetime.now():%H:%M}"
    log.info(summary)
    line_notify(f"マクロミル自動回答{summary}")
    log.info("=== 終了 ===")


if __name__ == "__main__":
    main()
