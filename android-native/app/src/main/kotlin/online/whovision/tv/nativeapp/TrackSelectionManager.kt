package online.whovision.tv.nativeapp

import androidx.media3.common.C
import androidx.media3.common.TrackSelectionOverride
import androidx.media3.common.TrackSelectionParameters
import androidx.media3.common.Tracks
import androidx.media3.common.util.UnstableApi

/** Mutates only the requested audio/text selection in the supplied Media3 parameters. */
@UnstableApi
object TrackSelectionManager {
    @JvmStatic fun configure(builder: TrackSelectionParameters.Builder, tracks: Tracks, type: Int,
                             choice: MediaTrackHelper.Choice?, off: Boolean, language: String?): Boolean {
        if (type != C.TRACK_TYPE_AUDIO && type != C.TRACK_TYPE_TEXT) return false
        if (off && (type != C.TRACK_TYPE_TEXT || choice != null)) return false
        val group = if (choice != null) MediaTrackHelper.resolve(tracks, type, choice) ?: return false else null
        builder.clearOverridesOfType(type).setTrackTypeDisabled(type, off)
        if (group != null && choice != null)
            builder.setOverrideForType(TrackSelectionOverride(group.mediaTrackGroup, choice.index))
        if (type == C.TRACK_TYPE_AUDIO) {
            if (language.isNullOrEmpty()) builder.setPreferredAudioLanguages() else builder.setPreferredAudioLanguages(language)
        } else {
            if (language.isNullOrEmpty()) builder.setPreferredTextLanguages() else builder.setPreferredTextLanguages(language)
        }
        return true
    }
    @JvmStatic fun disabled(parameters: TrackSelectionParameters, tracks: Tracks): Boolean =
        parameters.disabledTrackTypes.contains(C.TRACK_TYPE_TEXT) &&
            tracks.groups.none { it.type == C.TRACK_TYPE_TEXT && it.isSelected }
}
