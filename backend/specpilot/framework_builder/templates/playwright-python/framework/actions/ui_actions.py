"""Common browser actions in one place.

Playwright already waits for elements, so these methods add no extra waits.
Page objects may also call the Playwright API directly.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from playwright.sync_api import Download, FrameLocator, Locator, Page, expect

from framework.utils.files.folder_utils import ensure_folder
from framework.utils.log_utils import get_logger

log = get_logger("ui")
Target = str | Locator


class UiActions:
    def __init__(self, page: Page):
        self.page = page

    def locate(self, target: Target) -> Locator:
        return self.page.locator(target) if isinstance(target, str) else target

    # Navigation
    def open(self, url: str = "") -> None:
        log.info("Open %s", url or "start page")
        self.page.goto(url)

    def reload(self) -> None:
        self.page.reload()

    def go_back(self) -> None:
        self.page.go_back()

    def wait_for_url(self, url: str) -> None:
        self.page.wait_for_url(url)

    # Mouse and keyboard
    def click(self, target: Target) -> None:
        self.locate(target).click()

    def double_click(self, target: Target) -> None:
        self.locate(target).dblclick()

    def right_click(self, target: Target) -> None:
        self.locate(target).click(button="right")

    def hover(self, target: Target) -> None:
        self.locate(target).hover()

    def press(self, key: str) -> None:
        self.page.keyboard.press(key)

    def drag_and_drop(self, source: Target, destination: Target) -> None:
        self.locate(source).drag_to(self.locate(destination))

    def scroll_into_view(self, target: Target) -> None:
        self.locate(target).scroll_into_view_if_needed()

    # Forms
    def fill(self, target: Target, value: str) -> None:
        self.locate(target).fill(value)

    def type_slowly(self, target: Target, value: str, delay_ms: int = 50) -> None:
        """Types key by key, for fields that react to each key press."""
        self.locate(target).press_sequentially(value, delay=delay_ms)

    def clear(self, target: Target) -> None:
        self.locate(target).clear()

    def select_by_text(self, target: Target, text: str) -> None:
        self.locate(target).select_option(label=text)

    def select_by_value(self, target: Target, value: str) -> None:
        self.locate(target).select_option(value=value)

    def check(self, target: Target) -> None:
        self.locate(target).check()

    def uncheck(self, target: Target) -> None:
        self.locate(target).uncheck()

    def upload_file(self, target: Target, *files: str) -> None:
        self.locate(target).set_input_files(list(files))

    # Reading
    def text(self, target: Target) -> str:
        return (self.locate(target).text_content() or "").strip()

    def texts(self, target: Target) -> list[str]:
        return [t.strip() for t in self.locate(target).all_text_contents()]

    def value(self, target: Target) -> str:
        return self.locate(target).input_value()

    def attribute(self, target: Target, name: str) -> str | None:
        return self.locate(target).get_attribute(name)

    def count(self, target: Target) -> int:
        return self.locate(target).count()

    def is_visible(self, target: Target) -> bool:
        return self.locate(target).is_visible()

    def read_table(self, target: Target) -> list[dict[str, str]]:
        """Reads an HTML table as a list of rows keyed by column header."""
        return self.locate(target).evaluate("""(table) => {
            const headers = Array.from(table.querySelectorAll('thead th, tr:first-child th')).map((h) => h.textContent.trim());
            return Array.from(table.querySelectorAll('tbody tr')).map((row) => {
                const cells = Array.from(row.querySelectorAll('td')).map((c) => c.textContent.trim());
                return Object.fromEntries(cells.map((c, i) => [headers[i] || 'column' + (i + 1), c]));
            });
        }""")

    # Waits, only for cases auto waiting does not cover
    def wait_for_visible(self, target: Target) -> None:
        expect(self.locate(target)).to_be_visible()

    def wait_for_hidden(self, target: Target) -> None:
        expect(self.locate(target)).to_be_hidden()

    def wait_for_network_idle(self) -> None:
        self.page.wait_for_load_state("networkidle")

    # Frames, tabs and dialogs
    def frame(self, selector: str) -> FrameLocator:
        return self.page.frame_locator(selector)

    def new_tab(self, action: Callable[[], None]) -> Page:
        """Runs an action that opens a new tab and returns that tab."""
        with self.page.context.expect_page() as info:
            action()
        tab = info.value
        tab.wait_for_load_state()
        return tab

    def accept_next_dialog(self, prompt_text: str | None = None) -> None:
        """Accepts the next alert, confirm or prompt. Call before the action that opens it."""
        self.page.once("dialog", lambda d: d.accept(prompt_text) if prompt_text is not None else d.accept())

    def dismiss_next_dialog(self) -> None:
        self.page.once("dialog", lambda d: d.dismiss())

    def download(self, action: Callable[[], None], folder: str = "downloads") -> Path:
        """Runs an action that downloads a file, saves it in downloads/ and returns the path."""
        with self.page.expect_download() as info:
            action()
        file: Download = info.value
        target = ensure_folder(folder) / file.suggested_filename
        file.save_as(target)
        return target

    # Browser state
    def execute_script(self, script: str, arg=None):
        return self.page.evaluate(script, arg)

    def cookies(self) -> list:
        return self.page.context.cookies()

    def add_cookie(self, name: str, value: str) -> None:
        self.page.context.add_cookies([{"name": name, "value": value, "url": self.page.url}])

    def clear_cookies(self) -> None:
        self.page.context.clear_cookies()

    def local_storage_item(self, key: str) -> str | None:
        return self.page.evaluate("(k) => localStorage.getItem(k)", key)

    def screenshot(self) -> bytes:
        return self.page.screenshot(full_page=True)
