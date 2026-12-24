package online.whovision.tv.nativeapp;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;

/**
 * Frente C — política pura de layout (Detalhes / Player / Perfis).
 *
 * Regra central: nenhum elemento sobrepõe outro. Toda medida aqui é
 * calculada a partir da largura real disponível, em fluxo (LinearLayout),
 * nunca com margens negativas nem posições absolutas sobre texto/botões.
 * Arte (backdrop/capa/foto) é sempre inteira (FIT_CENTER na UI); aqui só
 * decidimos a caixa reservada para ela.
 */
final class NativeFrenteC {
    private NativeFrenteC() {}

    // ---- Perfis: "Quem vai assistir?" -------------------------------------
    // Auditoria v19: a linha media 320dp num espaço útil de 292dp no
    // celular de 360dp. Causa: a conta descontava só o padding da
    // caixa (20+20), mas o root também consome 14+14. Espaço útil
    // real = largura - 68 (root 28 + caixa 40); célula + margens
    // (6+6) têm de caber nele em qualquer largura, sem piso que
    // estoure (antes célula mínima de 118dp estourava em 320dp).
    static final int PROFILE_CHROME_DP = 68;

    /** Colunas que cabem sem apertar: célula mínima de 132dp + respiro. */
    static int profileColumns(int widthDp, boolean tv, int total) {
        if (total <= 0) return 1;
        int fit = Math.max(1, (widthDp - 56) / 132);
        int cap = 6;
        return Math.max(1, Math.min(total, Math.min(cap, fit)));
    }

    /** Largura da célula: divide o espaço útil real, com teto premium. */
    static int profileCellWidthDp(int widthDp, boolean tv, int total) {
        int cols = profileColumns(widthDp, tv, total);
        int available = widthDp - PROFILE_CHROME_DP - cols * 12;
        int cell = available / cols;
        return Math.max(1, Math.min(tv ? 188 : 176, cell));
    }

    /** Avatar quadrado dentro da célula, com respiro lateral garantido. */
    static int profileAvatarDp(int cellWidthDp) {
        return Math.max(1, Math.min(152, cellWidthDp - 28));
    }

    // ---- Detalhes ----------------------------------------------------------
    /** Hero 16:9 pela largura do diálogo, com teto para o texto caber. */
    static int detailsHeroHeightDp(int dialogWidthDp, boolean tv) {
        int byRatio = Math.round(Math.max(dialogWidthDp, 280) * 9f / 16f);
        return Math.max(150, Math.min(tv ? 340 : 260, byRatio));
    }

    /** Diálogo de detalhes: tela cheia no celular, cartão largo na TV. */
    static int detailsDialogWidthDp(int widthDp, boolean tv) {
        if (!tv) return Math.max(widthDp, 280);
        return Math.min(1020, Math.max(560, widthDp - 64));
    }

    static float detailsDialogHeightFraction(boolean tv) {
        return tv ? 0.92f : 0.97f;
    }

    /** Capa 2:3 ao lado do título; some (0) em largura muito estreita. */
    static int detailsPosterWidthDp(int widthDp, boolean tv) {
        if (tv) return 168;
        if (widthDp < 340) return 0;
        return widthDp >= 600 ? 148 : 112;
    }

    /**
     * Chips de metadados reais (ano, nota, duração, gênero, categoria):
     * só entra o que a lista/TMDB realmente mandou, sem duplicar.
     */
    static List<String> metaChips(String year, double rating, String duration,
                                  String genre, String category) {
        LinkedHashSet<String> chips = new LinkedHashSet<>();
        addChip(chips, year);
        if (rating > 0) {
            chips.add("★ " + String.format(Locale.forLanguageTag("pt-BR"),
                    "%.1f", rating));
        }
        addChip(chips, duration);
        addChip(chips, genre);
        addChip(chips, category);
        return new ArrayList<>(chips);
    }

    private static void addChip(LinkedHashSet<String> chips, String value) {
        if (value == null) return;
        String clean = value.trim();
        if (!clean.isEmpty()) chips.add(clean);
    }

    static String favoriteLabel(boolean favorite) {
        return favorite ? "♥  Favorito" : "♡  Favoritar";
    }

    static String watchLabel(boolean series, long resumeMs,
                             String firstEpisodeLabel) {
        if (series) {
            return firstEpisodeLabel == null || firstEpisodeLabel.isEmpty()
                    ? "▶  Ver temporadas e episódios"
                    : "▶  Assistir " + firstEpisodeLabel;
        }
        return resumeMs > 0 ? "▶  Continuar assistindo" : "▶  Assistir";
    }

    static String seasonChipLabel(int season, int episodes) {
        return "Temporada " + season + (episodes > 0 ? " · " + episodes : "");
    }

    static String episodesSummary(int seasons, int episodes) {
        return seasons + (seasons == 1 ? " temporada" : " temporadas")
                + " · " + episodes + (episodes == 1 ? " episódio" : " episódios");
    }

    /**
     * Elenco real sem duplicar e com teto: cada linha é
     * {nome, personagem, foto}; nome vazio nunca vira card.
     */
    static List<String[]> cleanCast(List<String[]> raw, int limit) {
        List<String[]> out = new ArrayList<>();
        LinkedHashSet<String> seen = new LinkedHashSet<>();
        if (raw == null) return out;
        for (String[] person : raw) {
            if (person == null || person.length == 0) continue;
            String name = person[0] == null ? "" : person[0].trim();
            if (name.isEmpty()) continue;
            if (name.length() > 90) name = name.substring(0, 90);
            if (!seen.add(name.toLowerCase(Locale.ROOT))) continue;
            String character = person.length > 1 && person[1] != null
                    ? person[1].trim() : "";
            if (character.length() > 90) character = character.substring(0, 90);
            String photo = person.length > 2 && person[2] != null
                    ? person[2].trim() : "";
            out.add(new String[]{name, character, photo});
            if (out.size() >= Math.max(1, limit)) break;
        }
        return out;
    }

    /** Nome achatado "Um, Dois" (lista antiga) vira pessoas, sem inventar. */
    static List<String[]> castFromFlat(String flat) {
        List<String[]> out = new ArrayList<>();
        if (flat == null) return out;
        for (String part : flat.split(",")) {
            String name = part.trim();
            if (!name.isEmpty()) out.add(new String[]{name, "", ""});
        }
        return out;
    }

    static String initialOf(String name) {
        if (name == null || name.trim().isEmpty()) return "?";
        return name.trim().substring(0, 1)
                .toUpperCase(Locale.forLanguageTag("pt-BR"));
    }

    // ---- Player: OSD único horizontal --------------------------------------
    /**
     * Ordem única dos botões do OSD. Inteira/PiP vivem no topo (não
     * duplicam embaixo); guia/programação só ao vivo; episódios,
     * velocidade e seek só em VOD. Qualidade sempre presente.
     */
    static List<String> osdActions(boolean live, boolean hasHolder) {
        List<String> actions = new ArrayList<>();
        actions.add("play");
        if (!live) {
            actions.add("seek_back");
            actions.add("seek_forward");
        }
        if (live && hasHolder) actions.add("guide");
        if (hasHolder) actions.add("favorite");
        if (live && hasHolder) {
            actions.add("program");
            actions.add("previous");
            actions.add("channel_down");
            actions.add("channel_up");
        }
        if (live) {
            // Réplica: áudio/legenda também ao vivo, mas só aparecem
            // quando o stream traz a faixa de verdade (refreshTrackButtons).
            actions.add("audio");
            actions.add("subtitle");
        }
        if (!live) {
            actions.add("episodes");
            actions.add("next");
            actions.add("related");
            actions.add("audio");
            actions.add("subtitle");
            actions.add("speed");
        }
        actions.add("quality");
        actions.add("reload");
        actions.add("diagnostic");
        return actions;
    }

    /** Célula de cada botão circular: rótulo inteiro, sem encostar no vizinho. */
    static int osdCellWidthDp(boolean tv) { return tv ? 86 : 70; }
    static int osdCircleDp(boolean tv) { return tv ? 60 : 50; }

    /** Painel lateral (guia/episódios/relacionados): nunca cobre a tela toda. */
    static int sidePanelWidthDp(int widthDp, boolean tv) {
        int byFraction = Math.round(Math.max(widthDp, 320) * (tv ? 0.34f : 0.44f));
        return Math.max(264, Math.min(tv ? 420 : 360, byFraction));
    }

    /**
     * Réplica: relógio + data sempre na cápsula. O título elipsa em
     * fluxo (peso 1), então a data nunca sobrepõe nem corta botão.
     */
    static boolean showClockDate(boolean tv, int widthDp) {
        return true;
    }

    /** Seek rotulado pelo passo real aplicado (10s, acelerado no D-pad). */
    static String seekCaption(boolean forward, int seconds) {
        return (forward ? "Avançar " : "Voltar ") + Math.max(1, seconds) + "s";
    }
}
