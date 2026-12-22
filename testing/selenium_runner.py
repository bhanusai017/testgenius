"""Selenium helpers for real Software Under Test connections and browser execution."""
import os
import time
from pathlib import Path
from urllib.parse import urlparse


def validate_sut_url(url):
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Enter a valid HTTP or HTTPS application URL.")
    if parsed.username or parsed.password:
        raise ValueError("Application URLs must not contain credentials.")
    return parsed.geturl()


def analyze_application(url, timeout_seconds=15, driver_name="chrome"):
    url = validate_sut_url(url)
    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
        from selenium.webdriver.chrome.options import Options as ChromeOptions
        from selenium.webdriver.support.ui import WebDriverWait
    except ImportError as error:
        raise RuntimeError("Selenium is not installed. Run pip install -r requirements.txt.") from error

    if driver_name != "chrome":
        raise ValueError("The configured browser is not supported yet.")
    options = ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--window-size=1280,900")
    options.page_load_strategy = "normal"

    try:
        driver = webdriver.Chrome(options=options)
    except Exception as error:
        raise RuntimeError("Browser driver unavailable: {}".format(error)) from error

    try:
        driver.set_page_load_timeout(timeout_seconds)
        started = time.monotonic()
        driver.get(url)
        WebDriverWait(driver, timeout_seconds).until(
            lambda browser: browser.execute_script("return document.readyState") in ("interactive", "complete")
        )
        elapsed = time.monotonic() - started
        js = """
        const visible = el => {
          const style = getComputedStyle(el);
          const rect = el.getBoundingClientRect();
          return style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
        };
        const describe = el => ({
          tag: el.tagName.toLowerCase(),
          id: el.id || null,
          name: el.name || null,
          type: el.type || null,
          text: (el.innerText || el.value || el.getAttribute('aria-label') || el.placeholder || '').trim().slice(0,180),
          placeholder: el.placeholder || null
        });
        return {
          title: document.title,
          url: location.href,
          links: Array.from(document.querySelectorAll('a')).filter(visible).length,
          buttons: Array.from(document.querySelectorAll('button,[role="button"]')).filter(visible).length,
          inputs: Array.from(document.querySelectorAll('input,textarea')).filter(visible).map(describe),
          forms: Array.from(document.querySelectorAll('form')).filter(visible).map((form, index) => ({
            index,
            id: form.id || null,
            name: form.getAttribute('name') || null,
            action: form.action || location.href,
            fields: Array.from(form.querySelectorAll('input,textarea,select')).filter(visible).map(describe),
            buttons: Array.from(form.querySelectorAll('button,input[type="submit"]')).filter(visible).map(describe)
          })),
          selects: Array.from(document.querySelectorAll('select')).filter(visible).map(describe),
          visible_text: (document.body.innerText || '').trim().slice(0,5000)
        };
        """
        data = driver.execute_script(js)
        data["load_seconds"] = round(elapsed, 3)
        data["status"] = "connected"
        data["input_count"] = len(data["inputs"])
        data["button_count"] = data["buttons"]
        data["link_count"] = data["links"]
        data["form_count"] = len(data["forms"])
        data["select_count"] = len(data["selects"])
        return data
    except WebDriverException as error:
        raise RuntimeError("Selenium could not connect: {}".format(error)) from error
    finally:
        driver.quit()


def run_browser_test(url, driver_name="chrome"):
    try:
        from selenium import webdriver
    except ImportError as error:
        raise RuntimeError("Selenium is optional. Install it with: pip install selenium") from error

    if driver_name not in ("chrome", "firefox"):
        raise ValueError("driver_name must be 'chrome' or 'firefox'.")
    driver = webdriver.Chrome() if driver_name == "chrome" else webdriver.Firefox()
    try:
        driver.get(url)
        return {"title": driver.title, "current_url": driver.current_url}
    finally:
        driver.quit()
