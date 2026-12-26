package online.whovision.tv.nativeapp;

/** Pure VOD source-switch transaction. The Activity owns authorization, Media3 and UI;
 * this object owns only identity, playback checkpoint, permission to switch and commit.
 * No media URL or credential is kept here. All callbacks must use the transaction ticket
 * and the active media key captured when that source was prepared (not the holder's current key).
 */
final class NativeVodVariantSwitch {
    enum Alignment { EXACT, UNKNOWN, DISTINCT }
    enum Resume { SAME_POSITION, RESTART, CONFIRM }
    enum Phase { AUTHORIZING, PREPARING, ROLLBACK_AUTHORIZING, ROLLBACK_PREPARING, COMMITTED, RESTORED, REJECTED, FAILED }

    static final class Source {
        final String revision, work, episode, kind, ref;
        final long durationMs;
        final Alignment alignment;

        Source(String revision, String work, String episode, String kind, String ref,
               long durationMs, Alignment alignment) {
            this.revision = clean(revision); this.work = clean(work);
            this.episode = clean(episode); this.kind = clean(kind); this.ref = clean(ref);
            this.durationMs = durationMs > 0 ? durationMs : -1L;
            this.alignment = alignment == null ? Alignment.UNKNOWN : alignment;
        }

        boolean valid() {
            return !revision.isEmpty() && !work.isEmpty() && !ref.isEmpty()
                && (("movie".equals(kind) && episode.isEmpty()) ||
                    ("episode".equals(kind) && !episode.isEmpty()));
        }

        boolean sameWork(Source other) {
            return other != null && valid() && other.valid() && revision.equals(other.revision)
                && work.equals(other.work) && kind.equals(other.kind)
                && episode.equals(other.episode);
        }

        boolean sameSource(Source other) { return sameWork(other) && ref.equals(other.ref); }
    }

    static final class Checkpoint {
        final long positionMs, durationMs;
        final float speed;
        final boolean play;
        Checkpoint(long positionMs, long durationMs, float speed, boolean play) {
            this.durationMs = durationMs > 0 ? durationMs : -1L;
            this.positionMs = Math.max(0, positionMs);
            this.speed = !Float.isNaN(speed) && !Float.isInfinite(speed) && speed > 0f ? speed : 1f;
            this.play = play;
        }
    }

    static boolean comparableDuration(long a, long b) {
        return a > 0 && b > 0 && Math.abs(a - b) <= 2000L;
    }

    /** Duration agreement alone does not prove same cut. */
    static Resume recommendation(Source old, Source target, long actualOldDuration) {
        if (old == null || !old.sameWork(target) || old.sameSource(target)) return Resume.CONFIRM;
        if (target.alignment == Alignment.DISTINCT ||
            (actualOldDuration > 0 && target.durationMs > 0
                && !comparableDuration(actualOldDuration, target.durationMs))) return Resume.RESTART;
        return target.alignment == Alignment.EXACT
            && comparableDuration(actualOldDuration, target.durationMs) ? Resume.SAME_POSITION : Resume.CONFIRM;
    }

    final long ticket;
    final Source old, target;
    private Checkpoint checkpoint;
    private final Resume resume;
    private Phase phase = Phase.AUTHORIZING;
    private boolean ready, frame;
    NativeVodVariantSwitch(long ticket, Source old, Source target, Resume choice, Checkpoint checkpoint) {
        if (ticket <= 0 || old == null || !old.sameWork(target) || old.sameSource(target)
                || checkpoint == null || choice == null || choice == Resume.CONFIRM
                || (choice == Resume.SAME_POSITION && recommendation(old, target, checkpoint.durationMs) == Resume.RESTART))
            throw new IllegalArgumentException("Invalid VOD variant transaction");
        this.ticket = ticket; this.old = old; this.target = target; this.resume = choice;
        this.checkpoint = checkpoint;
    }
    Phase phase() { return phase; }
    Checkpoint checkpoint() { return checkpoint; }
    boolean pending() {
        return phase == Phase.AUTHORIZING || phase == Phase.PREPARING
                || phase == Phase.ROLLBACK_AUTHORIZING || phase == Phase.ROLLBACK_PREPARING;
    }
    long position() {
        return phase == Phase.ROLLBACK_AUTHORIZING || phase == Phase.ROLLBACK_PREPARING ||
            phase == Phase.RESTORED || resume == Resume.SAME_POSITION ? checkpoint.positionMs : 0L;
    }

    /** Capture the freshest old position/play state after authorization, just before replacing it. */
    boolean authorized(long token, Source actual, Checkpoint latest) {
        if (token != ticket || phase != Phase.AUTHORIZING || !target.sameSource(actual) || latest == null)
            return false;
        checkpoint = latest;
        phase = Phase.PREPARING; ready = frame = false;
        return true;
    }

    /** Both readiness and a frame belonging to this exact prepared source are mandatory.
     * Media position must start in the requested window; a different cut may not be silently clamped. */
    boolean ready(long token, Source actual, long durationMs, long positionMs, boolean seekable) {
        if (!matchesPreparation(token, actual)) return false;
        if (phase == Phase.PREPARING && resume == Resume.SAME_POSITION
                && (!seekable || !comparableDuration(checkpoint.durationMs, durationMs)
                    || checkpoint.positionMs >= durationMs)) {
            phase = Phase.ROLLBACK_AUTHORIZING; ready = frame = false; return false;
        }
        if (durationMs <= 0 || positionMs < 0 || (position() > 0 && !seekable)
                || Math.abs(position() - positionMs) > 2000L) return false;
        ready = true; return commitIfReady();
    }
    boolean rendered(long token, Source actual) {
        if (!matchesPreparation(token, actual)) return false;
        frame = true; return commitIfReady();
    }

    /** Authorization failure never replaces the current source. Preparation failure rolls back. */
    boolean failed(long token, Source actual) {
        if (token != ticket || actual == null) return false;
        if (phase == Phase.AUTHORIZING && target.sameSource(actual)) phase = Phase.REJECTED;
        else if (phase == Phase.PREPARING && target.sameSource(actual)) phase = Phase.ROLLBACK_AUTHORIZING;
        else if ((phase == Phase.ROLLBACK_AUTHORIZING || phase == Phase.ROLLBACK_PREPARING)
                && old.sameSource(actual)) phase = Phase.FAILED;
        else return false;
        ready = frame = false; return true;
    }
    boolean rollbackAuthorized(long token, Source actual) {
        if (token != ticket || phase != Phase.ROLLBACK_AUTHORIZING || !old.sameSource(actual)) return false;
        phase = Phase.ROLLBACK_PREPARING; ready = frame = false; return true;
    }
    private boolean matchesPreparation(long token, Source source) {
        return token == ticket && ((phase == Phase.PREPARING && target.sameSource(source))
            || (phase == Phase.ROLLBACK_PREPARING && old.sameSource(source)));
    }
    private boolean commitIfReady() {
        if (!ready || !frame) return false;
        phase = phase == Phase.PREPARING ? Phase.COMMITTED : Phase.RESTORED;
        return true;
    }

    static String subtitleNotice(String providerLabel, int selectableTextTracks) {
        return selectableTextTracks == 0 && "legendado".equalsIgnoreCase(clean(providerLabel))
            ? "Versão legendada da lista; as legendas podem estar no vídeo e não ser removíveis."
            : "";
    }
    private static String clean(String value) { return value == null ? "" : value.trim(); }
}
