# Native VOD audio and subtitles — preview 2.0.28

The native player presents a two-column, XML-backed RecyclerView modal mounted in the existing player stage. This avoids a second window and keeps the existing immersive/rotation, focus, Back, touch and playback lifecycle. Kotlin MediaTrackHelper/TrackSelectionManager handle actual Media3 tracks and overrides, not catalogue promises. Explicit audio/text choices stay open; Concluir or Back closes only the modal. Each row uses its group/index/format, and selection is read from current renderer tracks. Language and subtitle-off preferences remain scoped to the currently authorized profile. Variant sources remain a separate, reauthorized flow.

Media3 handles embedded audio/text in supported MP4/MKV/HLS/TS/DASH sources; underlying decoder support differs by hardware. Burned-in subtitles cannot be turned off. Single-language sources have no fabricated alternatives. DASH sidecar attachment is restricted to grants confirming one period; embedded DASH tracks do not need this flag.

Optional external tracks are accepted only from the authorized VOD playback response:
```json
{"subtitle_tracks":[{"url":"https://example.invalid/subtitle.vtt","mime":"text/vtt","language":"pt-BR","label":"Português"}],"dash_period_count":1}
```
This is an optional native capability, not a new backend provider discovery feature: no external tracks appear unless the existing authorized response supplies them. HTTPS only, no redirects, max eight tracks, 1MiB each, bounded preload, malformed or unavailable subtitles omitted. Prepared bytes remain process-local and are exposed to Media3 by ephemeral virtual URLs; no credentials or file contents are recorded. Audio/video origin, authorization and live transport remain unchanged.

Synthetic fixtures cover real MP4/MKV/TS/HLS/DASH, actual same-language audio groups and authorized SRT/VTT cues. Real provider lists and physical Fire TV hardware still need acceptance testing.
