"""Claude's mouse, keyboard and screen tools. Imported only when Claude is used, since its library is large."""

from anthropic.tools import ToolError
from anthropic.tools.computer import (
    BetaAbstractComputerToolset20260801,
    BetaComputerCursorPositionResult,
    BetaScreenshotResult,
)

from .agent import NOT_YET, encode
from .driver import Refused

UNSUPPORTED = ("hold_key", "left_mouse_down", "left_mouse_up")
ACTIONS = {"mouse_move", "left_click", "right_click", "middle_click", "double_click", "triple_click",
           "left_click_drag", "scroll", "type", "key"}


def _screenshot(image):
    return BetaScreenshotResult(data=encode(image), media_type="image/jpeg")


class Desktop(BetaAbstractComputerToolset20260801):
    """Passes the AI's requests to the driver, which checks every one."""

    def __init__(self, driver, look_only=False):
        off = [m for m in vars(Desktop) if m in ACTIONS] if look_only else []
        # The driver knows what is under the pointer and asks the user itself.
        # Here, only refuse actions this class does not provide.
        super().__init__(configs={name: {"enabled": False} for name in (*UNSUPPORTED, *off)},
                         confirm=lambda context: context.member in vars(Desktop) and context.member not in off)
        self.driver = driver

    def execute(self, context, name, input):
        if self.driver.in_background and not self.driver.control.shares_mouse and name != "wait":
            raise ToolError(NOT_YET)
        try:
            return self._toolset_member_method(name)(context, input)
        except Refused as reason:
            raise ToolError(str(reason)) from reason

    def _click(self, input, button="left", count=1):
        modifiers = [m.strip().lower() for m in (input.text or "").split("+") if m.strip()]
        self.driver.click(input.coordinate or self.driver.cursor(), button, count, modifiers)

    def screenshot(self, context, input):
        return _screenshot(self.driver.screenshot())

    def zoom(self, context, input):
        return _screenshot(self.driver.zoom(input.region))

    def cursor_position(self, context, input):
        x, y = self.driver.cursor()
        return BetaComputerCursorPositionResult(x=x, y=y)

    def mouse_move(self, context, input):
        self.driver.move(input.coordinate)

    def left_click(self, context, input):
        self._click(input)

    def right_click(self, context, input):
        self._click(input, "right")

    def middle_click(self, context, input):
        self._click(input, "middle")

    def double_click(self, context, input):
        self._click(input, count=2)

    def triple_click(self, context, input):
        self._click(input, count=3)

    def left_click_drag(self, context, input):
        if input.text:
            raise ToolError("Holding a key while dragging is not supported.")
        self.driver.drag(input.start_coordinate, input.coordinate)

    def scroll(self, context, input):
        if input.text:
            raise ToolError("Holding a key while scrolling is not supported.")
        self.driver.scroll(input.coordinate or self.driver.cursor(), input.scroll_direction,
                           input.scroll_amount)

    def type(self, context, input):
        self.driver.type(input.text)

    def key(self, context, input):
        self.driver.key(input.text, 1 if input.repeat is None else input.repeat)

    def wait(self, context, input):
        self.driver.wait(input.duration)
