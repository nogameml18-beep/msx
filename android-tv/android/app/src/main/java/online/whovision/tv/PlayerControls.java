package online.whovision.tv;

import android.graphics.Color;
import android.graphics.drawable.GradientDrawable;
import android.text.TextUtils;
import android.view.*;
import android.widget.*;
import androidx.appcompat.app.AlertDialog;
import androidx.media3.common.*;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.ui.AspectRatioFrameLayout;
import androidx.media3.ui.PlayerView;
import java.util.ArrayList;
import java.util.Locale;

@UnstableApi
final class PlayerControls extends FrameLayout {
    private final boolean live, tv;
    private final LinearLayout panel, failure;
    private final Button toggle, lock, audio, subtitles, fit, retry;
    private final TextView time, status;
    private final SeekBar seek;
    private Player player;
    private boolean locked, dragging;
    private int scale;
    private final Runnable hide = this::hidePanel;
    private void hidePanel() {
        panel.setVisibility(GONE);
        lock.setVisibility(GONE);
    }
    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (player == null || panel.getVisibility() != VISIBLE) return;
            toggle.setText(player.getPlayWhenReady() ? "Pausar" : "Reproduzir");
            if (!live && !dragging) {
                long pos = player.getCurrentPosition(), total = player.getDuration();
                seek.setEnabled(total > 0 && player.isCurrentMediaItemSeekable());
                seek.setProgress(total > 0 ? (int)(1000 * pos / total) : 0);
                time.setText(clock(pos) + " / " + clock(total));
            }
            postDelayed(this, 500);
        }
    };

    PlayerControls(PlayerActivity activity, PlayerView video, boolean live, Runnable restart) {
        super(activity);
        this.live = live;
        tv = MainActivity.isTelevision(activity);
        panel = column();
        addView(panel, new LayoutParams(-1, -2, Gravity.BOTTOM));
        String title = activity.getIntent().getStringExtra("title");
        String sub = activity.getIntent().getStringExtra("subtitle");
        TextView heading = label((live ? "● AO VIVO    " : "") + (title == null ? "" : title)
            + (TextUtils.isEmpty(sub) ? "" : "   ·   " + sub));
        heading.setTextSize(17);
        heading.setSingleLine();
        heading.setEllipsize(TextUtils.TruncateAt.END);
        panel.addView(heading, new LinearLayout.LayoutParams(-1,-2));
        LinearLayout progress = new LinearLayout(activity);
        progress.setGravity(Gravity.CENTER_VERTICAL);
        panel.addView(progress);
        progress.setVisibility(live ? GONE : VISIBLE);
        time = label("");
        seek = new SeekBar(activity);
        seek.setMax(1000);
        seek.setFocusable(false);
        progress.addView(seek, new LinearLayout.LayoutParams(0,dp(40),1));
        progress.addView(time);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onStartTrackingTouch(SeekBar bar) {
                dragging = true;
                removeCallbacks(hide);
            }
            @Override public void onProgressChanged(SeekBar bar, int value, boolean user) {
                if (user && player != null) time.setText(clock(player.getDuration()*value/1000));
            }
            @Override public void onStopTrackingTouch(SeekBar bar) {
                if (player != null && player.getDuration() > 0)
                    player.seekTo(player.getDuration()*bar.getProgress()/1000);
                dragging = false;
                showPanel();
            }
        });
        LinearLayout transport = row(panel);
        if (!live && !tv) button(transport,"−10 s", () -> skip(-1));
        toggle = button(transport,"Pausar",this::togglePlay);
        if (!live && !tv) button(transport,"+10 s", () -> skip(1));
        LinearLayout options = row(panel);
        audio = button(options,"Áudio", () -> choose(C.TRACK_TYPE_AUDIO));
        subtitles = button(options,"Legendas", () -> choose(C.TRACK_TYPE_TEXT));
        tracks(Tracks.EMPTY);
        int[] modes = {AspectRatioFrameLayout.RESIZE_MODE_FIT,
            AspectRatioFrameLayout.RESIZE_MODE_FILL, AspectRatioFrameLayout.RESIZE_MODE_ZOOM};
        String[] labels = {"Ajustar","Preencher","Zoom"};
        fit = button(options,labels[0], () -> {
            scale = (scale + 1) % modes.length;
            video.setResizeMode(modes[scale]);
            updateFit(labels[scale]);
        });
        lock = button(null,"Travar", () -> {
            locked = !locked;
            showPanel();
        });
        LayoutParams corner = new LayoutParams(-2,-2, Gravity.END|Gravity.TOP);
        corner.setMargins(dp(20),dp(16),dp(20),0);
        addView(lock,corner);
        status = label("Reconectando…");
        status.setBackgroundColor(0xee191328);
        addView(status,new LayoutParams(-2,-2,Gravity.CENTER));
        failure = column();
        failure.setBackgroundColor(0xff100d19);
        failure.addView(label("Não foi possível reproduzir. Verifique a conexão e tente novamente."));
        LinearLayout actions = row(failure);
        retry = button(actions,"Tentar novamente",restart);
        button(actions,"Voltar",activity::finish);
        addView(failure,new LayoutParams(-1,-1));
        failure.setVisibility(GONE);
        status.setVisibility(GONE);
        GestureDetector gestures = new GestureDetector(activity,new GestureDetector.SimpleOnGestureListener(){
            @Override public boolean onDown(MotionEvent e) { return true; }
            @Override public boolean onSingleTapConfirmed(MotionEvent e) {
                if (panel.isShown()) hide.run(); else showPanel();
                return true;
            }
            @Override public boolean onDoubleTap(MotionEvent e) {
                if (locked || live) showPanel();
                else if (e.getX() < getWidth()*.4) skip(-1);
                else if (e.getX() > getWidth()*.6) skip(1);
                return true;
            }
        });
        setOnTouchListener((v,e) -> failure.isShown() || gestures.onTouchEvent(e));
    }

    private int dp(int n) { return Math.round(n*getResources().getDisplayMetrics().density); }

    private TextView label(String value) {
        TextView v = new TextView(getContext());
        v.setTextColor(Color.WHITE);
        v.setText(value);
        v.setPadding(dp(8),dp(6),dp(8),dp(6));
        return v;
    }

    private LinearLayout column() {
        LinearLayout l = new LinearLayout(getContext());
        l.setOrientation(LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER);
        l.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            new int[]{0x7709090b,0xf5110b1f}));
        l.setPadding(dp(20),dp(8),dp(20),dp(16));
        return l;
    }

    private LinearLayout row(LinearLayout parent) {
        LinearLayout r = new LinearLayout(getContext());
        r.setGravity(Gravity.CENTER);
        parent.addView(r);
        return r;
    }

    private void paint(Button b, boolean focused) {
        GradientDrawable bg = new GradientDrawable();
        bg.setCornerRadius(dp(24));
        bg.setColor(focused ? 0xff6d28d9 : 0xee272035);
        bg.setStroke(dp(2), focused ? 0xffd4baff : 0xff413451);
        b.setBackground(bg);
    }

    private Button button(LinearLayout parent, String text, Runnable action) {
        Button b = new Button(getContext());
        b.setText(text);
        b.setTextColor(Color.WHITE);
        b.setAllCaps(false);
        b.setMinHeight(dp(44));
        b.setPadding(dp(14),0,dp(14),0);
        paint(b,false);
        b.setOnFocusChangeListener((v,on) -> paint(b,on));
        b.setOnClickListener(v -> {
            scheduleHide();
            action.run();
        });
        if (parent != null) {
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-2,dp(44));
            p.setMargins(dp(4),dp(3),dp(4),dp(3));
            parent.addView(b,p);
        }
        return b;
    }

    private static String clock(long ms) {
        if (ms < 0) return "--:--";
        long seconds = ms/1000;
        return String.format(Locale.ROOT,"%02d:%02d:%02d",seconds/3600,seconds/60%60,seconds%60);
    }

    void attach(Player p) { player = p; }
    void detach() {
        player = null;
        removeCallbacks(tick);
        removeCallbacks(hide);
    }
    void ready() {
        failure.setVisibility(GONE);
        status.setVisibility(GONE);
        showPanel();
    }
    void reconnecting() { status.setVisibility(VISIBLE); }
    void error() {
        locked = false;
        hide.run();
        status.setVisibility(GONE);
        failure.setVisibility(VISIBLE);
        retry.requestFocus();
    }
    private void updateFit(String name) { fit.setText(name); }
    private void scheduleHide() {
        removeCallbacks(hide);
        postDelayed(hide,4000);
    }
    private void showPanel() {
        if (player == null || failure.getVisibility() == VISIBLE) return;
        panel.setVisibility(locked ? GONE : VISIBLE);
        lock.setVisibility(tv ? GONE : VISIBLE);
        lock.setText(locked ? "Destravar" : "Travar");
        if (tv) toggle.requestFocus();
        removeCallbacks(tick);
        post(tick);
        scheduleHide();
    }
    boolean dismiss() {
        if (!panel.isShown() || !tv) return false;
        hide.run();
        return true;
    }
    private void skip(int direction) {
        if (player == null || live || locked) return;
        if (player.isCurrentMediaItemSeekable())
            player.seekTo(PlaybackPolicy.seek(player.getCurrentPosition(),player.getDuration(),direction));
        showPanel();
    }
    private void togglePlay() {
        if (player == null || locked) return;
        player.setPlayWhenReady(!player.getPlayWhenReady());
        showPanel();
    }

    boolean handle(KeyEvent e) {
        if (player == null || failure.isShown()) return false;
        int code = e.getKeyCode();
        if (e.getAction() != KeyEvent.ACTION_DOWN) return false;
        if (code == KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE) {
            togglePlay();
            return true;
        }
        if (code == KeyEvent.KEYCODE_DPAD_CENTER || code == KeyEvent.KEYCODE_ENTER ||
                code == KeyEvent.KEYCODE_NUMPAD_ENTER) {
            if (!panel.isShown()) {
                showPanel();
                return true;
            }
        }
        if (code == KeyEvent.KEYCODE_DPAD_LEFT || code == KeyEvent.KEYCODE_DPAD_RIGHT) {
            if (!live && (!panel.isShown() || toggle.hasFocus())) {
                skip(code == KeyEvent.KEYCODE_DPAD_LEFT ? -1 : 1);
                return true;
            }
        }
        if (code >= KeyEvent.KEYCODE_DPAD_UP && code <= KeyEvent.KEYCODE_DPAD_RIGHT && !panel.isShown()) {
            showPanel();
            return true;
        }
        scheduleHide();
        return false;
    }

    private ArrayList<TrackSelectionOverride> options(Tracks tracks,int type) {
        ArrayList<TrackSelectionOverride> values = new ArrayList<>();
        for (Tracks.Group group : tracks.getGroups()) {
            if (group.getType() != type) continue;
            for (int i=0;i<group.length;i++) if (group.isTrackSupported(i))
                values.add(new TrackSelectionOverride(group.getMediaTrackGroup(),i));
        }
        return values;
    }

    void tracks(Tracks tracks) {
        audio.setVisibility(options(tracks,C.TRACK_TYPE_AUDIO).size()>1 ? VISIBLE : GONE);
        subtitles.setVisibility(options(tracks,C.TRACK_TYPE_TEXT).isEmpty() ? GONE : VISIBLE);
    }

    private void choose(int type) {
        if (player == null) return;
        removeCallbacks(hide);
        var choices = options(player.getCurrentTracks(),type);
        boolean text = type == C.TRACK_TYPE_TEXT;
        ArrayList<String> labels = new ArrayList<>();
        labels.add(text ? "Desativadas" : "Automático");
        for (var choice : choices) {
            Format f = choice.mediaTrackGroup.getFormat(choice.trackIndices.get(0));
            String name = f.label != null ? f.label : f.language;
            labels.add(labels.size()+" · "+(name == null ? "Faixa" : name));
        }
        AlertDialog dialog = new AlertDialog.Builder(getContext())
            .setTitle(text ? "Legendas" : "Áudio")
            .setItems(labels.toArray(new String[0]),(d,index) -> {
                if (player == null) return;
                var params = player.getTrackSelectionParameters().buildUpon()
                    .clearOverridesOfType(type).setTrackTypeDisabled(type,text && index == 0);
                if (index > 0) params.setOverrideForType(choices.get(index-1));
                player.setTrackSelectionParameters(params.build());
            }).create();
        dialog.setOnDismissListener(d -> showPanel());
        dialog.show();
    }
}
