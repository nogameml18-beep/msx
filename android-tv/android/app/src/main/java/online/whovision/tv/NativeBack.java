package online.whovision.tv;

/** Small protocol shared with the standalone /tv frontend; no browser-history exit fallback. */
final class NativeBack {
    static final String SCRIPT = """
        (() => {
          if (window !== top || location.origin !== 'https://tv.whovision.online'
              || location.pathname !== '/tv'
              || new URLSearchParams(location.search).get('from') === 'msx') return 'ignored';
          try {
            if (typeof window.WhoVisionHandleBack === 'function') {
              const result = window.WhoVisionHandleBack();
              return result === 'exit' || result === 'handled' ? result : 'ignored';
            }
            // Servers deployed before the Back protocol still understand Escape.
            // Only dispatch in-page input; do not traverse WebView history or exit.
            (document.activeElement || document).dispatchEvent(new KeyboardEvent('keydown', {
              key: 'Escape', code: 'Escape', bubbles: true, cancelable: true
            }));
            return 'handled';
          } catch (_) {
            return 'ignored';
          }
        })()
        """;

    private NativeBack() {}

    static boolean isExit(String jsonResult) {
        // evaluateJavascript encodes a JavaScript string as a JSON string.
        return "\"exit\"".equals(jsonResult);
    }

    static String platform(boolean television) {
        return television ? "android_tv" : "android_mobile";
    }
}
