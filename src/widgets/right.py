import logging
from urllib.parse import urlsplit, urlunsplit

from PySide6 import QtWebEngineWidgets
from PySide6 import QtWebEngineCore

from PySide6.QtCore import QUrl
from PySide6.QtCore import Signal

from PySide6 import QtWidgets
from PySide6.QtCore import QByteArray

from PySide6.QtWebEngineCore import QWebEngineHttpRequest
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInfo
from PySide6.QtWebEngineCore import QWebEnginePage

from adblockparser import AdblockRules

with open("src/ytb/easylist.txt", "r", encoding="utf-8") as _:
    raw_rules = _.readlines()
    rules = AdblockRules(raw_rules)

log = logging.getLogger("ytdl.browser")


class WebEngineUrlRequestInterceptor(QtWebEngineCore.QWebEngineUrlRequestInterceptor):
    open_url = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.open_url.connect(lambda url: self.parent.webview.setUrl(QUrl(url)))

    @staticmethod
    def theme_redirect(is_main_frame: bool, url: str, theme: str):
        """URL to redirect to so the page opens with the app theme, or None.

        Only top-level page navigations are redirected. YouTube's own API calls
        (for example /youtubei/v1/get_watch?...) must never be touched: turning
        them into a page navigation makes the browser show a 405 error.
        """
        if not is_main_frame:
            return None
        parts = urlsplit(url)
        if parts.netloc not in ("www.youtube.com", "youtube.com"):
            return None
        if f"theme={theme}" in parts.query:
            return None
        if parts.path == "/watch":
            return urlunsplit(parts._replace(query=f"theme={theme}&{parts.query}"))
        if parts.path in ("", "/") and not parts.query:
            return urlunsplit(parts._replace(query=f"theme={theme}"))
        return None

    def interceptRequest(self, info):
        url = info.requestUrl().toString()
        theme = self.parent.config['theme'][0].lower()
        is_page = info.resourceType() in (
            QWebEngineUrlRequestInfo.ResourceTypeMainFrame,
            QWebEngineUrlRequestInfo.ResourceTypeNavigationPreloadMainFrame,
        )
        redirect = self.theme_redirect(is_page, url, theme)
        if redirect:
            log.debug("theme redirect: %s -> %s", url, redirect)
            self.open_url.emit(redirect)  # queued to the GUI thread
            return
        if rules.should_block(url):
            log.debug("blocked (easylist): %s", url)
            info.block(True)
            return
        elif "adformat" in url:
            log.debug("blocked (adformat): %s", url)
            info.block(True)
            return
        elif "ads" in url:
            log.debug("blocked (ads): %s", url)
            info.block(True)
            return
        elif "ad.doubleclick" in url:
            log.debug("blocked (doubleclick): %s", url)
            info.block(True)
            return

class LoggingPage(QWebEnginePage):
    """QWebEnginePage that writes browser problems to the log file."""

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level != QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel:
            log.debug("console[%s] %s (%s:%s)", level.name, message[:300], source[-60:], line)

    def certificateError(self, error):
        log.warning("certificate error: %s %s", error.description(), error.url().toString())
        return False


class RightWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__()
        self.parent = parent

        self.right_layout = QtWidgets.QGridLayout()
        self.setLayout(self.right_layout)
        self.right_layout.setContentsMargins(10, 0, 0, 0)

        self.setMinimumWidth(self.parent.right_width)
        self.setMaximumWidth(self.parent.right_width + self.parent.left_width)
        self.parent.webview = self._youtube_browser_widget()
        self.parent.webview.setObjectName = u"webview"
        self.right_layout.addWidget(self.parent.webview)

    def _youtube_browser_widget(self):
        browser = QtWebEngineWidgets.QWebEngineView()
        self.parent._profile = QtWebEngineCore.QWebEngineProfile("F_Youtube", browser)  # Fuck Youtube = F_Youtube
        self.parent._profile.setPersistentCookiesPolicy(QtWebEngineCore.QWebEngineProfile.ForcePersistentCookies)

        # self.parent.cookie_store = self.parent._profile.cookieStore()  # for cookies
        # self.parent.cookie_store.cookieAdded.connect(self.parent.onCookieAdded)  # for cookies
        # self.parent.cookies = []  # for cookies

        self.parent.webpage = LoggingPage(self.parent._profile, browser)
        browser.setPage(self.parent.webpage)

        browser.loadFinished.connect(lambda ok: log.info("page loaded ok=%s url=%s", ok, browser.url().toString()[:200]))
        browser.renderProcessTerminated.connect(lambda status, code: log.error("render process terminated: %s %s", status, code))
        self._adblock()
        self.dark_mode_yt(browser)

        return browser

    def dark_mode_yt(self, browser):
        url = QWebEngineHttpRequest()
        url.setHeader(
            QByteArray(b'cookie'),
            QByteArray('CONSENT=YES+,\
                       CONSISTENCY=APAR8ns3uxo7ct7gBg55K_ihesLT02MnRwMLB6PgW3oVmKqoUI1MEpLBsE0g49xnK_Tb,\
                       GPS=0,\
                       PREF=f4=4000000&tz=Europe.Berlin&f6=400,\
                       SOCS=CAISFggDEgk0NzUzMDQ3NzEaBWVuLUdCIAEaBgiAqKmZBg,\
                       '.replace("                       ", "").encode())
        )
        url.setUrl("https://www.youtube.com")
        browser.load(url)
        url.setUrl(f"https://www.youtube.com/?theme={self.parent.config['theme'][0].lower()}&themeRefresh=1")
        browser.load(url)
        
        # browser.load(QtCore.QUrl("https://www.youtube.com/?theme=dark&themeRefresh=1"))
        # browser.load(QtCore.QUrl("https://www.yewtu.be"))

    def _adblock(self):
        # TODO: Make ads traffic filter work
        # https://github.com/qutebrowser/qutebrowser/issues/6480
        # https://bugreports.qt.io/browse/QTBUG-51185
        # https://forum.qt.io/topic/131378/enabling-extensions-on-pyqt
        self.parent._interceptor = WebEngineUrlRequestInterceptor(parent=self.parent)
        self.parent._profile.setUrlRequestInterceptor(self.parent._interceptor)
