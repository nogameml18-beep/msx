package online.whovision.tv.nativeapp;

import java.text.NumberFormat;
import java.util.Locale;

/**
 * Frente B — réplica do layout de referência (identidade roxo WhoVision,
 * sem marca de terceiros) para Ao vivo, Filmes, Séries, detalhes,
 * Minha lista, Futebol, busca e configurações.
 *
 * Pure layout/label policy only: no Android types, so every rule is
 * unit-testable on the JVM. Nothing here invents data — counts, EPG
 * titles, years and ratings only format values the list/backend sent;
 * absent values produce empty labels and the UI hides the element.
 */
final class NativeReplicaB {
    private NativeReplicaB() {}

    private static final Locale PT = Locale.forLanguageTag("pt-BR");

    // ---- Layout: sidebar de categorias (TV paisagem) x chips (mobile) ----

    /** Reference: TV landscape gets a category sidebar; touch/portrait
     *  gets a horizontal chip rail above the content. Narrow TV windows
     *  (split screen) fall back to chips so nothing is squeezed. */
    static boolean useSidebar(boolean tv, int widthDp) {
        return tv && widthDp >= 900;
    }

    /** Sidebar width: wide enough for "Categoria · 1.234" on one line,
     *  capped so the grid/preview keep the majority of the screen. */
    static int sidebarWidthDp(int widthDp) {
        int w = widthDp / 4;
        if (w < 230) w = 230;
        if (w > 300) w = 300;
        return w;
    }

    /** Live preview beside the channel list only when there is real
     *  room (TV landscape); otherwise it stacks above the list. */
    static boolean previewBesideList(boolean tv, int widthDp) {
        return tv && widthDp >= 900;
    }

    static int previewWidthDp(int widthDp) {
        int w = widthDp / 3;
        if (w < 340) w = 340;
        if (w > 460) w = 460;
        return w;
    }

    /** Poster columns for the *content* area (sidebar already removed),
     *  sized so a whole 2:3 cover + title fits without clipping:
     *  mobile portrait 360dp -> 3, TV 1280dp with sidebar -> 5. */
    static int contentColumns(int contentWidthDp, boolean tv) {
        int target = tv ? 178 : 104;
        int cols = (Math.max(0, contentWidthDp) + 7) / (target + 7);
        int min = contentWidthDp >= 300 ? 3 : 2;
        if (cols < min) cols = min;
        if (cols > 7) cols = 7;
        return cols;
    }

    /** Card width inside a manual row (coleções/busca/relacionados):
     *  exact fit for the row, never wider than the screen. */
    static int rowCardWidthDp(int availableDp, int cols, int gapDp) {
        if (cols <= 0) return Math.max(0, availableDp);
        int w = (availableDp - gapDp * (cols - 1)) / cols;
        return Math.max(72, w);
    }

    // ---- Contagens e rótulos (só números reais do payload) ----

    static String grouped(int value) {
        return NumberFormat.getIntegerInstance(PT).format(value);
    }

    /** "1.234 canais" / "1 canal" / "856 títulos"; empty when unknown. */
    static String countLabel(int total, boolean live) {
        if (total < 0) return "";
        if (live) return grouped(total) + (total == 1 ? " canal" : " canais");
        return grouped(total) + (total == 1 ? " título" : " títulos");
    }

    /** Category chip/sidebar row: name + real count when the backend
     *  sent one; selected state is painted by the background, the
     *  check is a redundant cue for touch users. */
    static String categoryLabel(String name, int count, boolean selected) {
        String base = name == null || name.trim().isEmpty() ? "Categoria" : name.trim();
        String label = count >= 0 ? base + "  ·  " + grouped(count) : base;
        return selected ? label + "  ✓" : label;
    }

    /** Channel number inside the current page flow (page base is the
     *  same 36-per-page the pagination bar already assumes). */
    static String channelNumber(int pageBase, int indexInPage) {
        int n = Math.max(0, pageBase) + Math.max(0, indexInPage) + 1;
        return n < 10 ? "00" + n : n < 100 ? "0" + n : String.valueOf(n);
    }

    static String searchHint(String tab) {
        if ("live".equals(tab)) return "Buscar canal";
        if ("sport".equals(tab)) return "Buscar canal de esporte";
        if ("series".equals(tab)) return "Buscar série";
        if ("movie".equals(tab)) return "Buscar filme";
        return "Filme, série ou canal";
    }

    static String emptyLabel(String tab, String query, String categoryName) {
        String q = query == null ? "" : query.trim();
        if (!q.isEmpty()) return "Nenhum resultado para “" + q + "”. "
            + "Confira a busca ou limpe o filtro para ver tudo.";
        if ("sport".equals(tab)) return "Nenhuma categoria esportiva disponível nesta lista.";
        if ("live".equals(tab)) return "Nenhum canal nesta categoria nesta lista.";
        String cat = categoryName == null ? "" : categoryName.trim();
        if (!cat.isEmpty() && !"Todos".equals(cat))
            return "Nenhum título em “" + cat + "” nesta lista.";
        return "Nenhum título encontrado nesta categoria.";
    }

    // ---- EPG inline/preview (100% da lista; sem dado, sem texto) ----

    /** "AGORA · Jornal  19:00–20:00" from real titles/times only. */
    static String epgNowLabel(String title, String startClock, String endClock) {
        String t = title == null ? "" : title.trim();
        if (t.isEmpty()) return "";
        String label = "AGORA · " + t;
        if (startClock != null && !startClock.isEmpty()
                && endClock != null && !endClock.isEmpty())
            label += "  " + startClock + "–" + endClock;
        return label;
    }

    static String epgNextLabel(String title, String startClock) {
        String t = title == null ? "" : title.trim();
        if (t.isEmpty()) return "";
        String label = "A seguir · " + t;
        if (startClock != null && !startClock.isEmpty()) label += "  " + startClock;
        return label;
    }

    /** First non-empty of the EPG title fields some lists embed in the
     *  channel row itself; empty when the row carries no EPG. */
    static String firstNonEmpty(String... values) {
        if (values == null) return "";
        for (String v : values) if (v != null && !v.trim().isEmpty()) return v.trim();
        return "";
    }

    /** Guide date chip: Hoje/Amanhã + real formatted date of that day. */
    static String guideDayChip(int offset, String formattedDate) {
        String date = formattedDate == null ? "" : formattedDate.trim();
        if (offset == 0) return date.isEmpty() ? "Hoje" : "Hoje · " + date;
        if (offset == 1) return date.isEmpty() ? "Amanhã" : "Amanhã · " + date;
        return date.isEmpty() ? "Em " + offset + " dias" : date;
    }

    // ---- Cards VOD / detalhes ----

    /** "2024 · ★ 8,5" from real year/rating; empty parts are dropped,
     *  never replaced by invented values. */
    static String cardMeta(String year, String rating) {
        String y = year == null ? "" : year.trim();
        if (y.length() > 4) y = y.substring(0, 4);
        if (!y.matches("\\d{4}")) y = "";
        String r = rating == null ? "" : rating.trim().replace('.', ',');
        double value = 0;
        try { value = Double.parseDouble(r.replace(',', '.')); }
        catch (NumberFormatException ignored) { value = 0; }
        String star = value > 0 ? "★ " + r : "";
        if (!y.isEmpty() && !star.isEmpty()) return y + "  ·  " + star;
        return y.isEmpty() ? star : y;
    }

    /** Section heading with real count: "FAVORITOS · 12". */
    static String sectionLabel(String title, int count) {
        String base = title == null ? "" : title.trim();
        return count >= 0 ? base + "  ·  " + grouped(count) : base;
    }
}
