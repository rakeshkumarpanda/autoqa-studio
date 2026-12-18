"""Every browser action in one place, each with an explicit wait.

A target is a locator tuple, for example (By.ID, "login-button"). A plain string is read as CSS.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable
from urllib.parse import urljoin

from selenium.common.exceptions import ElementClickInterceptedException, StaleElementReferenceException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from framework.config import config

Target = tuple[str, str] | str


class UiActions:
    def __init__(self, driver: WebDriver, timeout_seconds: float | None = None):
        self.driver = driver
        self.wait = WebDriverWait(driver, timeout_seconds or config.timeout_seconds, ignored_exceptions=[StaleElementReferenceException])

    @staticmethod
    def by(target: Target) -> tuple[str, str]:
        return (By.CSS_SELECTOR, target) if isinstance(target, str) else target

    # Waits
    def wait_for_visible(self, target: Target) -> WebElement:
        return self.wait.until(EC.visibility_of_element_located(self.by(target)), f"{target} did not become visible")

    def wait_for_clickable(self, target: Target) -> WebElement:
        return self.wait.until(EC.element_to_be_clickable(self.by(target)), f"{target} did not become clickable")

    def wait_for_hidden(self, target: Target) -> None:
        self.wait.until(EC.invisibility_of_element_located(self.by(target)), f"{target} is still visible")

    def wait_for_text(self, target: Target, expected: str) -> str:
        """Waits until the element's text equals the expected text, for values that change after an action."""
        def has_text(_driver) -> str | bool:
            found = self.driver.find_elements(*self.by(target))
            current = found[0].text.strip() if found else ""
            return current if current == expected else False

        return self.wait.until(has_text, f"Text of {target} did not become {expected!r}")

    def wait_for_text_containing(self, target: Target, part: str) -> str:
        """Waits until the element's text contains the given part."""
        def has_part(_driver) -> str | bool:
            found = self.driver.find_elements(*self.by(target))
            current = found[0].text.strip() if found else ""
            return current if part in current else False

        return self.wait.until(has_part, f"Text of {target} did not contain {part!r}")

    def wait_for_url(self, part: str) -> None:
        self.wait.until(EC.url_contains(part), f"URL did not contain {part}")

    def wait_for_title(self, part: str) -> None:
        self.wait.until(EC.title_contains(part))

    def wait_for_page_load(self) -> None:
        self.wait.until(lambda d: d.execute_script("return document.readyState") == "complete")

    # Navigation
    def open(self, url: str = "") -> None:
        self.driver.get(urljoin(config.base_url, url) if config.base_url else url)
        self.wait_for_page_load()

    def refresh(self) -> None:
        self.driver.refresh()
        self.wait_for_page_load()

    def go_back(self) -> None:
        self.driver.back()

    def current_url(self) -> str:
        return self.driver.current_url

    def title(self) -> str:
        return self.driver.title

    # Mouse and keyboard
    def click(self, target: Target) -> None:
        element = self.wait_for_clickable(target)
        # Pages with smooth scrolling move while the driver clicks, so the click can land on the wrong spot.
        # Moving the element to the middle of the screen first, without animation, avoids that.
        self.driver.execute_script('arguments[0].scrollIntoView({block: "center", behavior: "instant"});', element)
        try:
            element.click()
        except ElementClickInterceptedException:
            # Another element covers the target, for example a sticky header, or the page is still scrolling.
            # Bring it to the middle of the screen and keep trying until the timeout.
            self.scroll_into_view(target)

            def clicked(_driver) -> bool:
                try:
                    self.wait_for_clickable(target).click()
                    return True
                except ElementClickInterceptedException:
                    return False

            self.wait.until(clicked, f"Element {target} stayed covered by another element")

    def js_click(self, target: Target) -> None:
        self.driver.execute_script("arguments[0].click();", self.wait_for_visible(target))

    def double_click(self, target: Target) -> None:
        ActionChains(self.driver).double_click(self.wait_for_clickable(target)).perform()

    def right_click(self, target: Target) -> None:
        ActionChains(self.driver).context_click(self.wait_for_clickable(target)).perform()

    def hover(self, target: Target) -> None:
        ActionChains(self.driver).move_to_element(self.wait_for_visible(target)).perform()

    def drag_and_drop(self, source: Target, destination: Target) -> None:
        ActionChains(self.driver).drag_and_drop(self.wait_for_visible(source), self.wait_for_visible(destination)).perform()

    def press_key(self, key: str) -> None:
        ActionChains(self.driver).send_keys(key).perform()

    def scroll_into_view(self, target: Target) -> None:
        self.driver.execute_script('arguments[0].scrollIntoView({block: "center", behavior: "instant"});', self.driver.find_element(*self.by(target)))

    def scroll_to_bottom(self) -> None:
        self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")

    # Forms
    def type(self, target: Target, text: str) -> None:
        element = self.wait_for_clickable(target)
        element.clear()
        if element.get_attribute("value"):
            element.send_keys(Keys.CONTROL, "a", Keys.DELETE)
        element.send_keys(text)

    def clear(self, target: Target) -> None:
        self.wait_for_clickable(target).clear()

    def select_by_text(self, target: Target, text: str) -> None:
        Select(self.wait_for_visible(target)).select_by_visible_text(text)

    def select_by_value(self, target: Target, value: str) -> None:
        Select(self.wait_for_visible(target)).select_by_value(value)

    def set_checked(self, target: Target, checked: bool = True) -> None:
        element = self.wait_for_clickable(target)
        if element.is_selected() != checked:
            element.click()

    def upload_file(self, target: Target, file: str) -> None:
        """Sends a file path to an input of type file. The input may be hidden."""
        self.wait.until(EC.presence_of_element_located(self.by(target))).send_keys(str(Path(file).resolve()))

    # Reading
    def text(self, target: Target) -> str:
        return self.wait_for_visible(target).text.strip()

    def texts(self, target: Target) -> list[str]:
        return [e.text.strip() for e in self.driver.find_elements(*self.by(target))]

    def value(self, target: Target) -> str:
        return self.wait_for_visible(target).get_attribute("value") or ""

    def attribute(self, target: Target, name: str) -> str | None:
        return self.wait_for_visible(target).get_attribute(name)

    def count(self, target: Target) -> int:
        return len(self.driver.find_elements(*self.by(target)))

    def is_visible(self, target: Target) -> bool:
        found = self.driver.find_elements(*self.by(target))
        return bool(found) and found[0].is_displayed()

    def read_table(self, target: Target) -> list[dict[str, str]]:
        """Reads an HTML table as a list of rows keyed by column header."""
        return self.driver.execute_script("""
            const table = arguments[0];
            const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => h.textContent.trim());
            return Array.from(table.querySelectorAll('tbody tr')).map((row) => {
                const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent.trim());
                return Object.fromEntries(cells.map((c, i) => [headers[i] || 'column' + (i + 1), c]));
            });""", self.wait_for_visible(target))

    # Frames, windows and alerts
    def switch_to_frame(self, target: Target | int) -> None:
        if isinstance(target, int):
            self.driver.switch_to.frame(target)
        else:
            self.wait.until(EC.frame_to_be_available_and_switch_to_it(self.by(target)))

    def switch_to_main_page(self) -> None:
        self.driver.switch_to.default_content()

    def switch_to_new_window(self, action: Callable[[], None]) -> str:
        """Runs an action that opens a new tab or window, then moves to it. Returns the old window handle."""
        original = self.driver.current_window_handle
        before = set(self.driver.window_handles)
        action()
        self.wait.until(EC.new_window_is_opened(list(before)))
        self.driver.switch_to.window(next(h for h in self.driver.window_handles if h not in before))
        return original

    def switch_to_window(self, handle: str) -> None:
        self.driver.switch_to.window(handle)

    def close_window_and_return(self, handle: str) -> None:
        self.driver.close()
        self.driver.switch_to.window(handle)

    def accept_alert(self, text: str | None = None) -> str:
        alert = self.wait.until(EC.alert_is_present())
        message = alert.text
        if text is not None:
            alert.send_keys(text)
        alert.accept()
        return message

    def dismiss_alert(self) -> str:
        alert = self.wait.until(EC.alert_is_present())
        message = alert.text
        alert.dismiss()
        return message

    # Browser state
    def execute_script(self, script: str, *args):
        return self.driver.execute_script(script, *args)

    def add_cookie(self, name: str, value: str) -> None:
        self.driver.add_cookie({"name": name, "value": value})

    def cookie(self, name: str) -> str | None:
        found = self.driver.get_cookie(name)
        return found["value"] if found else None

    def clear_cookies(self) -> None:
        self.driver.delete_all_cookies()

    def local_storage_item(self, key: str) -> str | None:
        return self.driver.execute_script("return localStorage.getItem(arguments[0]);", key)

    def screenshot(self) -> bytes:
        return self.driver.get_screenshot_as_png()
