"""WebEngine policy: bundled files only, external links open in the browser."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from kashkul.resources import WEB

log = logging.getLogger(__name__)
_LEVELS = {
    QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel: logging.ERROR,
    QWebEnginePage.JavaScriptConsoleMessageLevel.WarningMessageLevel: logging.WARNING,
}


class LocalOnly(QWebEngineUrlRequestInterceptor):
    """Block every request that is not a bundled asset or the WebChannel script."""

    def interceptRequest(self, info):
        url = info.requestUrl()
        if url.scheme() in {"qrc", "data"}:
            return
        if url.isLocalFile() and Path(url.toLocalFile()).resolve().is_relative_to(WEB):
            return
        info.block(True)


class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, line, source):
        log.log(_LEVELS.get(level, logging.INFO), "JS %s:%s %s", source, line, message[:4000])

    def __init__(self, profile, parent=None, document: str = "index.html"):
        super().__init__(profile, parent)
        self.document = WEB / document

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if url.isLocalFile() and Path(url.toLocalFile()).resolve() == self.document:
            return True
        clicked = navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
        if clicked and url.scheme() in {"https", "http"}:
            QDesktopServices.openUrl(url)
        return False


class View(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)


def create_page(owner, document: str, channel_object, name: str = "native") -> tuple[View, Page]:
    """A view showing one bundled document, with its own off-the-record profile and
    the WebChannel object ``channel_object`` published as ``name``."""
    view = View(owner)
    profile = QWebEngineProfile()  # off the record: nothing written to disk
    interceptor = LocalOnly(profile)
    profile.setUrlRequestInterceptor(interceptor)
    page = Page(profile, view, document)
    # A profile must outlive its pages: owned by the page, it is deleted after it.
    profile.setParent(page)
    options = page.settings()
    options.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
    options.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
    options.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
    view.setPage(page)
    channel = QWebChannel(page)
    channel.registerObject(name, channel_object)
    page.setWebChannel(channel)
    return view, page


def document_url(document: str) -> QUrl:
    return QUrl.fromLocalFile(str(WEB / document))
