package online.whovision.tv.nativeapp

import androidx.media3.common.C
import androidx.media3.common.Format
import androidx.media3.common.Tracks
import androidx.media3.common.util.UnstableApi

/** The identity is scoped to a specific MediaItem; no guessed track/language. */
@UnstableApi
object MediaTrackHelper {
    data class Key(val groupIndex: Int, val trackIndex: Int, val groupId: String, val format: Format)
    data class Choice(val key: Key, val group: Tracks.Group, val index: Int, val ordinal: Int,
                      val title: String, val selected: Boolean, val supported: Boolean)

    @JvmStatic fun choices(tracks: Tracks, type: Int): List<Choice> {
        val raw = ArrayList<Choice>()
        tracks.groups.forEachIndexed { groupIndex, group ->
            if (group.type != type) return@forEachIndexed
            for (index in 0 until group.length) {
                val format = group.getTrackFormat(index)
                val ordinal = raw.size + 1
                val base = NativeTrackLabels.label(format.label, format.language, format.channelCount,
                    type == C.TRACK_TYPE_AUDIO, ordinal)
                val label = enriched(base, format, type)
                raw.add(Choice(Key(groupIndex, index, group.mediaTrackGroup.id, format), group, index, ordinal,
                    label, group.isTrackSelected(index), group.isTrackSupported(index)))
            }
        }
        val totals = raw.groupingBy { it.title }.eachCount()
        val ordinals = HashMap<String, Int>()
        return raw.map { choice ->
            val next = (ordinals[choice.title] ?: 0) + 1
            ordinals[choice.title] = next
            choice.copy(title = NativeTrackLabels.disambiguate(choice.title, next, (totals[choice.title] ?: 0) > 1))
        }
    }

    private fun enriched(base: String, format: Format, type: Int): String {
        val extra = ArrayList<String>()
        if (format.roleFlags and C.ROLE_FLAG_DUB != 0 && type == C.TRACK_TYPE_AUDIO) extra.add("Dublado")
        if (format.roleFlags and C.ROLE_FLAG_COMMENTARY != 0) extra.add("Comentário")
        if (format.roleFlags and C.ROLE_FLAG_DESCRIBES_VIDEO != 0 && type == C.TRACK_TYPE_AUDIO) extra.add("Audiodescrição")
        if (type == C.TRACK_TYPE_TEXT) {
            if (format.roleFlags and (C.ROLE_FLAG_CAPTION or C.ROLE_FLAG_DESCRIBES_MUSIC_AND_SOUND) != 0) extra.add("CC")
            if (format.selectionFlags and C.SELECTION_FLAG_FORCED != 0) extra.add("Forçada")
        } else {
            when (format.sampleMimeType?.lowercase(java.util.Locale.ROOT)) {
                "audio/mp4a-latm" -> extra.add("AAC")
                "audio/ac3" -> extra.add("Dolby Digital")
                "audio/eac3", "audio/eac3-joc" -> extra.add("Dolby Digital Plus")
                "audio/ac4" -> extra.add("AC-4")
                "audio/opus" -> extra.add("Opus")
                "audio/mpeg" -> extra.add("MP3")
                "audio/vnd.dts", "audio/vnd.dts.hd" -> extra.add("DTS")
            }
        }
        return (listOf(base) + extra.filterNot { base.contains(it, ignoreCase = true) }).joinToString(" · ")
    }

    /** Equality of the full track group disallows a stale row from targeting another source. */
    @JvmStatic fun resolve(tracks: Tracks, type: Int, choice: Choice): Tracks.Group? {
        val index = choice.key.groupIndex
        val direct = tracks.groups.getOrNull(index)
        if (direct != null && matches(direct, type, choice)) return direct
        // A track refresh may reorder groups. Accept only one exact match.
        return tracks.groups.filter { matches(it, type, choice) }.singleOrNull()
    }
    private fun matches(group: Tracks.Group, type: Int, choice: Choice): Boolean =
        group.type == type && group.mediaTrackGroup == choice.group.mediaTrackGroup &&
            choice.index in 0 until group.length && group.getTrackFormat(choice.index) == choice.key.format &&
            group.isTrackSupported(choice.index)
}
