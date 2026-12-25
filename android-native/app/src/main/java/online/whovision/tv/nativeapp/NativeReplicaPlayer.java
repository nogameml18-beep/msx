package online.whovision.tv.nativeapp;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.TreeMap;

/**
 * Frente C réplica — política pura do player referência (H2/MaxPro) com
 * marca WhoVision roxa. Só decide a partir de dado real da lista/stream:
 * temporadas que existem no cache de episódios, dias de programação que
 * a lista devolveu (Hoje/Amanhã sempre como abas, com estado vazio
 * honesto quando a lista não manda), e a linha título/episódio/categoria
 * do topo sem duplicar texto. Nada aqui inventa metadado.
 */
final class NativeReplicaPlayer {
    private NativeReplicaPlayer() {}

    // ---- Topo: marca + título/episódio/categoria ---------------------------
    /** Marca WhoVision no topo só onde não aperta o título (fluxo, sem corte). */
    static boolean showBrand(boolean tv, int landscapeWidthDp) {
        return tv || landscapeWidthDp >= 640;
    }

    /**
     * Subtítulo do OSD: "T2:E5 · Categoria" (episódio real), só a
     * categoria, ou vazio. Nunca repete o título nem inventa episódio.
     */
    static String headerSubtitle(String title, String category,
                                 int season, int episode) {
        List<String> parts = new ArrayList<>();
        String code = NativeParity.episodeLabel(season, episode);
        if (!code.isEmpty()) parts.add(code);
        String cat = category == null ? "" : category.trim();
        String name = title == null ? "" : title.trim();
        if (!cat.isEmpty() && !cat.equalsIgnoreCase(name)) parts.add(cat);
        StringBuilder out = new StringBuilder();
        for (String part : parts) {
            if (out.length() > 0) out.append("  ·  ");
            out.append(part);
        }
        return out.toString();
    }

    // ---- Overlay de episódios: seletor de temporada real -------------------
    /** Temporadas presentes no cache, em ordem; -1 (desconhecida) fora. */
    static List<Integer> seasonsOf(List<JSONObject> episodes) {
        List<Integer> seasons = new ArrayList<>();
        if (episodes != null) {
            for (JSONObject episode : episodes) {
                int season = NativeLiveSession.seasonOf(episode);
                if (season >= 0 && !seasons.contains(season)) seasons.add(season);
            }
        }
        java.util.Collections.sort(seasons);
        return seasons;
    }

    /** Temporada aberta ao entrar no overlay: a do episódio tocando. */
    static int defaultSeason(List<JSONObject> episodes, JSONObject current) {
        List<Integer> seasons = seasonsOf(episodes);
        if (seasons.isEmpty()) return -1;
        int playing = NativeLiveSession.seasonOf(current);
        if (playing < 0 && episodes != null) {
            for (JSONObject episode : episodes)
                if (NativeLiveSession.sameEpisode(episode, current)) {
                    playing = NativeLiveSession.seasonOf(episode);
                    break;
                }
        }
        return seasons.contains(playing) ? playing : seasons.get(0);
    }

    /** Episódios de uma temporada; temporada -1 devolve todos os reais. */
    static List<JSONObject> episodesOfSeason(List<JSONObject> episodes,
                                             int season) {
        List<JSONObject> rows = new ArrayList<>();
        if (episodes == null) return rows;
        for (JSONObject episode : episodes)
            if (season < 0 || NativeLiveSession.seasonOf(episode) == season)
                rows.add(episode);
        return rows;
    }

    static String seasonChipLabel(int season, int count) {
        return "T" + season + (count > 0 ? " · " + count : "");
    }

    // ---- Programação Hoje/Amanhã (EPG 100% da lista) -----------------------
    /**
     * Agrupa a programação real por dia (0=Hoje .. 7). Prefere days[] do
     * backend; sem days[], agrupa as linhas planas pelo offset do dia.
     * Programa já terminado some de Hoje; dia sem linha real não entra
     * (a aba Amanhã mostra o estado vazio honesto, sem inventar grade).
     */
    static TreeMap<Integer, List<JSONObject>> programDays(
            JSONArray days, JSONArray flatRows, long nowSec,
            int zoneOffsetSec) {
        TreeMap<Integer, List<JSONObject>> byDay = new TreeMap<>();
        if (days != null) {
            for (int i = 0; i < days.length(); i++) {
                JSONObject day = days.optJSONObject(i);
                if (day == null) continue;
                int offset = day.optInt("offset", -1);
                JSONArray programs = day.optJSONArray("programs");
                if (offset < 0 || offset > 7 || programs == null) continue;
                List<JSONObject> rows = cleanPrograms(programs, offset, nowSec);
                if (!rows.isEmpty()) byDay.put(offset, rows);
            }
        }
        if (byDay.isEmpty() && flatRows != null) {
            for (int i = 0; i < flatRows.length(); i++) {
                JSONObject row = flatRows.optJSONObject(i);
                if (row == null || row.optString("title").trim().isEmpty())
                    continue;
                long start = row.optLong("start", 0);
                long end = row.optLong("end", 0);
                if (end > 0 && end <= nowSec) continue;
                int offset = NativeParity.epgDayOffset(
                        Math.max(start, nowSec), nowSec, zoneOffsetSec);
                if (offset < 0) continue;
                List<JSONObject> rows = byDay.get(offset);
                if (rows == null) { rows = new ArrayList<>(); byDay.put(offset, rows); }
                rows.add(row);
            }
        }
        return byDay;
    }

    private static List<JSONObject> cleanPrograms(JSONArray programs,
                                                  int offset, long nowSec) {
        List<JSONObject> rows = new ArrayList<>();
        for (int i = 0; i < programs.length(); i++) {
            JSONObject row = programs.optJSONObject(i);
            if (row == null || row.optString("title").trim().isEmpty()) continue;
            long end = row.optLong("end", 0);
            if (offset == 0 && end > 0 && end <= nowSec) continue;
            rows.add(row);
        }
        java.util.Collections.sort(rows, (a, b) -> Long.compare(
                a.optLong("start", 0), b.optLong("start", 0)));
        return rows;
    }

    /**
     * Abas da Programação: Hoje e Amanhã sempre (referência), mais os
     * dias seguintes que a lista realmente devolveu.
     */
    static List<Integer> programDayTabs(TreeMap<Integer, List<JSONObject>> byDay) {
        List<Integer> tabs = new ArrayList<>();
        tabs.add(0);
        tabs.add(1);
        if (byDay != null)
            for (Integer offset : byDay.keySet())
                if (offset > 1 && !tabs.contains(offset)) tabs.add(offset);
        return tabs;
    }

    /** Programa no ar agora (start <= agora < end), ou null. */
    static boolean isNow(JSONObject row, long nowSec) {
        if (row == null) return false;
        long start = row.optLong("start", 0), end = row.optLong("end", 0);
        return start > 0 && end > start && start <= nowSec && nowSec < end;
    }
}
